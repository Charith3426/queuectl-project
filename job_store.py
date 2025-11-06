import sqlite3
import datetime
import os
import json

DB_FILE = "queue.db"

def get_now():
    """Helper to get a standard UTC timestamp"""
    return datetime.datetime.now(datetime.timezone.utc)

def get_now_iso():
    """Helper to get a standard UTC timestamp string"""
    return get_now().isoformat()

class JobStore:
    def __init__(self, db_file=DB_FILE):
        self.db_file = db_file
        self.initialize()

    def initialize(self):
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                command TEXT NOT NULL,
                state TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_retries INTEGER NOT NULL DEFAULT 3,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                next_run_time TEXT NOT NULL 
            )
            """)
            conn.commit()
        except sqlite3.Error as e:
            print(f"An error occurred: {e}")
        finally:
            if conn:
                conn.close()

    def add_job(self, job_data):
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO jobs (id, command, state, attempts, max_retries, created_at, updated_at, next_run_time)
            VALUES (:id, :command, :state, :attempts, :max_retries, :created_at, :updated_at, :next_run_time)
            """, job_data)
            conn.commit()
            print(f"Successfully added job {job_data['id']} to database.")
        except sqlite3.Error as e:
            print(f"An error occurred while adding job: {e}")
        finally:
            if conn:
                conn.close()

    def get_pending_job(self):
        conn = None
        job = None
        try:
            conn = sqlite3.connect(self.db_file)
            conn.row_factory = sqlite3.Row 
            cursor = conn.cursor()
            
            # --- THIS IS THE CRITICAL CONCURRENCY STEP ---
            # 1. Start a transaction that locks the database
            cursor.execute("BEGIN IMMEDIATE") 
            
            # 2. Find a job that is ready
            cursor.execute("""
            SELECT * FROM jobs
            WHERE state = 'pending' AND next_run_time <= ?
            ORDER BY created_at
            LIMIT 1
            """, (get_now_iso(),))
            
            job_row = cursor.fetchone()
            
            if job_row:
                job = dict(job_row)
                # 3. "Lock" the job by setting its state to 'processing'
                #    This prevents any other worker from grabbing it.
                cursor.execute("""
                UPDATE jobs
                SET state = 'processing', updated_at = ?
                WHERE id = ?
                """, (get_now_iso(), job['id']))
            
            # 4. Commit the transaction, releasing the lock
            conn.commit()
                
        except sqlite3.Error as e:
            # If anything fails, roll back the transaction
            if conn:
                conn.rollback()
            print(f"An error occurred while fetching a job: {e}")
        finally:
            if conn:
                conn.close()
                
        return job

    # --- NEW FUNCTION ---
    def update_job_success(self, job_id):
        """
        Updates a job to the 'completed' state.
        """
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            cursor.execute("""
            UPDATE jobs
            SET state = 'completed', updated_at = ?
            WHERE id = ?
            """, (get_now_iso(), job_id))
            conn.commit()
        except sqlite3.Error as e:
            print(f"An error occurred while updating job {job_id}: {e}")
        finally:
            if conn:
                conn.close()

    # --- NEW FUNCTION (Retry Logic) ---
    def update_job_failure(self, job):
        """
        Handles the logic for a failed job (retry or move to DLQ).
        """
        conn = None
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            
            now = get_now()
            new_attempts = job['attempts'] + 1
            
            if new_attempts >= job['max_retries']:
                # --- MOVE TO DLQ ---
                new_state = 'dead'
                next_run = now.isoformat() # Doesn't matter, it won't run
                print(f"Job {job['id']} has failed max retries. Moving to 'dead' (DLQ).")
            else:
                # --- RETRY ---
                new_state = 'pending'
                # Exponential backoff: 2^attempts (e.g., 2, 4, 8 seconds)
                base_delay_seconds = 2 
                delay = base_delay_seconds ** new_attempts
                next_run_time = now + datetime.timedelta(seconds=delay)
                next_run = next_run_time.isoformat()
                print(f"Job {job['id']} failed. Retrying in {delay} seconds...")
            
            cursor.execute("""
            UPDATE jobs
            SET state = ?, attempts = ?, updated_at = ?, next_run_time = ?
            WHERE id = ?
            """, (new_state, new_attempts, now.isoformat(), next_run, job['id']))
            
            conn.commit()
            
        except sqlite3.Error as e:
            print(f"An error occurred while updating job {job['id']}: {e}")
        finally:
            if conn:
                conn.close()
    # ... (inside the JobStore class, after update_job_failure) ...

    def get_job_stats(self):
        """
        Returns a count of jobs in each state.
        """
        conn = None
        stats = {}
        try:
            conn = sqlite3.connect(self.db_file)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
            SELECT state, COUNT(*) as count
            FROM jobs
            GROUP BY state
            """)
            
            for row in cursor.fetchall():
                stats[row['state']] = row['count']
                
        except sqlite3.Error as e:
            print(f"An error occurred while getting stats: {e}")
        finally:
            if conn:
                conn.close()
        return stats

    def get_jobs_by_state(self, state):
        """
        Returns all jobs that match a given state.
        """
        conn = None
        jobs = []
        try:
            conn = sqlite3.connect(self.db_file)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            
            cursor.execute("""
            SELECT id, command, state, attempts, updated_at
            FROM jobs
            WHERE state = ?
            ORDER BY created_at
            """, (state,))
            
            for row in cursor.fetchall():
                jobs.append(dict(row))
                
        except sqlite3.Error as e:
            print(f"An error occurred while getting jobs: {e}")
        finally:
            if conn:
                conn.close()
        return jobs 
    # ... (inside the JobStore class, after get_jobs_by_state) ...

    def retry_dead_job(self, job_id):
        """
        Resets a 'dead' job back to 'pending' to be run again.
        Res"ets attempts to 0.
        """
        conn = None
        success = False
        try:
            conn = sqlite3.connect(self.db_file)
            cursor = conn.cursor()
            
            now = get_now_iso()
            
            cursor.execute("""
            UPDATE jobs
            SET state = 'pending', attempts = 0, updated_at = ?, next_run_time = ?
            WHERE id = ? AND state = 'dead'
            """, (now, now, job_id))
            
            conn.commit()
            
            # check_rowcount will be True if a row was actually updated
            success = cursor.rowcount > 0
            
        except sqlite3.Error as e:
            print(f"An error occurred while retrying job {job_id}: {e}")
            success = False
        finally:
            if conn:
                conn.close()
                
        return success               

# --- (if __name__ == "__main__" block is unchanged) ---
if __name__ == "__main__":
    print("Initializing database...")
    store = JobStore()
    print("Database is ready.")