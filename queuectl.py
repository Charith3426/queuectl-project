import argparse
import json
import uuid
import datetime
import subprocess
import time
from job_store import JobStore

def get_now():
    """Returns a timestamp string in a standard format."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

# --- ENQUEUE COMMAND FUNCTION ---
def enqueue_job(args):
    """Handles the 'enqueue' command."""
    print(f"Enqueuing job with data: {args.job_json}")
    try:
        job_data = json.loads(args.job_json)
    except json.JSONDecodeError:
        print("Error: Invalid JSON string provided.")
        return
    if "command" not in job_data:
        print("Error: The job JSON must include a 'command'.")
        return
    job_id = job_data.get("id", str(uuid.uuid4()))
    now = get_now()
    full_job = {
        "id": job_id, "command": job_data["command"], "state": "pending",
        "attempts": 0, "max_retries": job_data.get("max_retries", 3),
        "created_at": now, "updated_at": now, "next_run_time": now
    }
    try:
        store = JobStore()
        store.add_job(full_job)
        print(f"Successfully enqueued job {job_id}.")
    except Exception as e:
        print(f"Failed to enqueue job: {e}")

# --- WORKER COMMAND FUNCTION ---
def run_worker(args):
    """Handles the 'worker start' command."""
    print(f"Starting {args.count} worker(s)... Press Ctrl+C to stop.")
    store = JobStore()
    
    if args.count > 1:
        print("Warning: Running with --count > 1 is advanced.")
        print("This simple worker will process jobs one by one.")

    try:
        while True:
            job = store.get_pending_job()
            if not job:
                print("No pending jobs. Waiting...")
                time.sleep(5)
                continue
            
            print(f"Picked up job {job['id']}. Running command: {job['command']}")
            try:
                subprocess.run(job['command'], shell=True, check=True)
                print(f"Job {job['id']} completed successfully.")
                store.update_job_success(job['id'])
            except subprocess.CalledProcessError as e:
                print(f"Job {job['id']} FAILED. Error: {e}")
                store.update_job_failure(job)
            except Exception as e:
                print(f"An unexpected error occurred with job {job['id']}: {e}")
                store.update_job_failure(job)
            
    except KeyboardInterrupt:
        print("\nWorker shutting down gracefully.")

# --- STATUS COMMAND FUNCTION ---
def show_status(args):
    """Handles the 'status' command."""
    print("Fetching job status...")
    store = JobStore()
    stats = store.get_job_stats()
    
    print("\n--- Job Status ---")
    print(f"Pending:   {stats.get('pending', 0)}")
    print(f"Processing: {stats.get('processing', 0)}")
    print(f"Completed: {stats.get('completed', 0)}")
    print(f"Dead (DLQ): {stats.get('dead', 0)}")
    print("--------------------")
    print("Active Workers: 1 (This command doesn't track other processes)")

# --- LIST COMMAND FUNCTION ---
def list_jobs(args):
    """Handles the 'list' command."""
    print(f"Fetching '{args.state}' jobs...")
    store = JobStore()
    jobs = store.get_jobs_by_state(args.state)
    
    if not jobs:
        print(f"No jobs found with state '{args.state}'.")
        return
        
    print(f"\n--- {args.state.upper()} Jobs ({len(jobs)}) ---")
    for job in jobs:
        print(f"  ID: {job['id']}")
        print(f"     Command: {job['command']}")
        print(f"     Attempts: {job['attempts']}")
        print(f"     Updated: {job['updated_at']}")
        print("-" * 20)

# --- NEW: DLQ 'LIST' FUNCTION ---
def list_dlq_jobs(args):
    """Handles the 'dlq list' command."""
    print("Fetching 'dead' (DLQ) jobs...")
    store = JobStore()
    jobs = store.get_jobs_by_state('dead')
    
    if not jobs:
        print("No jobs found in DLQ.")
        return
        
    print(f"\n--- Dead Letter Queue (DLQ) ({len(jobs)}) ---")
    for job in jobs:
        print(f"  ID: {job['id']}")
        print(f"     Command: {job['command']}")
        print(f"     Attempts: {job['attempts']}")
        print(f"     Updated: {job['updated_at']}")
        print("-" * 20)

# --- NEW: DLQ 'RETRY' FUNCTION ---
def retry_dlq_job(args):
    """Handles the 'dlq retry' command."""
    job_id = args.job_id
    print(f"Attempting to retry job {job_id} from DLQ...")
    store = JobStore()
    
    success = store.retry_dead_job(job_id)
    
    if success:
        print(f"Successfully moved job {job_id} from 'dead' to 'pending'.")
    else:
        print(f"Error: Could not retry job {job_id}.")
        print("Ensure the job ID is correct and its state is 'dead'.")


# --- MAIN FUNCTION (UPDATED) ---
def main():
    parser = argparse.ArgumentParser(description="queuectl - A simple CLI job queue.")
    subparsers = parser.add_subparsers(title="Commands", dest="command", required=True)
    
    # --- Enqueue command ---
    enqueue_parser = subparsers.add_parser("enqueue", help="Add a new job to the queue.")
    enqueue_parser.add_argument("job_json", type=str, help="The job definition in JSON format.")
    enqueue_parser.set_defaults(func=enqueue_job)

    # --- Worker command ---
    worker_parser = subparsers.add_parser("worker", help="Manage workers.")
    worker_subparsers = worker_parser.add_subparsers(title="Worker Commands", dest="worker_command", required=True)
    start_parser = worker_subparsers.add_parser("start", help="Start a new worker process.")
    start_parser.add_argument("--count", type=int, default=1, help="Number of workers (for this simple version, only 1 is supported).")
    start_parser.set_defaults(func=run_worker)

    # --- Status command ---
    status_parser = subparsers.add_parser("status", help="Show summary of all job states.")
    status_parser.set_defaults(func=show_status)

    # --- List command ---
    list_parser = subparsers.add_parser("list", help="List jobs by state.")
    list_parser.add_argument("state", type=str, choices=['pending', 'processing', 'completed', 'dead'], help="The state to list jobs for.")
    list_parser.set_defaults(func=list_jobs)

    # --- DLQ command (NOW HAS SUB-COMMANDS) ---
    dlq_parser = subparsers.add_parser("dlq", help="View or retry DLQ jobs.")
    dlq_subparsers = dlq_parser.add_subparsers(title="DLQ Commands", dest="dlq_command", required=True)
    
    # 'dlq list' command
    dlq_list_parser = dlq_subparsers.add_parser("list", help="List all jobs in the DLQ.")
    dlq_list_parser.set_defaults(func=list_dlq_jobs)
    
    # 'dlq retry' command
    dlq_retry_parser = dlq_subparsers.add_parser("retry", help="Retry a specific job from the DLQ.")
    dlq_retry_parser.add_argument("job_id", type=str, help="The ID of the job to retry.")
    dlq_retry_parser.set_defaults(func=retry_dlq_job)
    
    
    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()