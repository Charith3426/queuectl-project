# QueueCTL - A Python CLI Job Queue

This is a solution for the Backend Developer Internship Assignment. It is a minimal, production-grade job queue system written in Python, using SQLite for persistent storage and robust database-level locking for concurrency.

### Demo Video

[click here to see demo viedo](https://drive.google.com/file/d/1G5pFoF3pXN6dKHXdgHzA6sdpuH-o79m9/view?usp=sharing)

---

## 🚀 Features

* **Persistent Jobs:** Uses SQLite (`queue.db`) so no jobs are lost on restart.
* **CLI Interface:** All functionality exposed through a `queuectl.py` CLI.
* **Concurrent & Safe:** Uses `BEGIN IMMEDIATE` database transactions to **prevent race conditions**. Multiple workers can be run safely without grabbing the same job.
* **Retry & Backoff:** Failed jobs automatically retry with **exponential backoff** (2s, 4s, 8s...).
* **Dead Letter Queue (DLQ):** Jobs that fail `max_retries` times are moved to a `dead` state for manual inspection.

---

## 🔧 Setup Instructions

### Prerequisites
* Python 3.14.0

### Installation

1.  **Clone the Repository:**
    ```bash
    git clone [your-github-repo-link]
    cd queuectl_project
    ```

2.  **Create a Virtual Environment:**
    ```bash
    python -m venv venv
    ```

3.  **Activate the Environment:**
    * **On Windows:**
        ```bash
        .\venv\Scripts\activate
        ```
    * **On Mac/Linux:**
        ```bash
        source venv/bin/activate
        ```

4.  **Initialize the Database:**
    Run the `job_store.py` script once to create the `queue.db` file.
    ```bash
    python job_store.py
    ```
    You should see: `Database initialized successfully at ...`

---

## 💻 Usage Examples

This system is designed to be run in at least two separate terminals.

### 1. Start the Worker

In **Terminal 1**, start the worker process. It will begin polling the database for jobs.
```bash
python queuectl.py worker start
```
**Output:**
```
Starting 1 worker(s)... Press Ctrl+C to stop.
No pending jobs. Waiting...
```

### 2. Enqueue Jobs

In **Terminal 2**, you can now add jobs to the queue.

**Example A: A Successful Job**
```bash
python queuectl.py enqueue "{\"id\":\"job-1\", \"command\":\"echo 'Hello from Job 1'\"}"
```
**Output (in Terminal 1):**
```
Picked up job job-1. Running command: echo 'Hello from Job 1'
Hello from Job 1
Job job-1 completed successfully.
No pending jobs. Waiting...
```

**Example B: A Failing Job (with Retries)**
We'll enqueue a job that `exit 1` (a shell command for "fail") and set it to retry 3 times.
```bash
python queuectl.py enqueue "{\"id\":\"fail-job\", \"command\":\"exit 1\", \"max_retries\":3}"
```
**Output (in Terminal 1):**
```
Picked up job fail-job. Running command: exit 1
Job fail-job FAILED. Error: Command 'exit 1' returned non-zero exit status 1.
Job fail-job failed. Retrying in 2 seconds...
Picked up job fail-job. Running command: exit 1
Job fail-job FAILED. Error: Command 'exit 1' returned non-zero exit status 1.
Job fail-job failed. Retrying in 4 seconds...
Picked up job fail-job. Running command: exit 1
Job fail-job FAILED. Error: Command 'exit 1' returned non-zero exit status 1.
Job fail-job has failed max retries. Moving to 'dead' (DLQ).
No pending jobs. Waiting...
```

### 3. Check System Status

In **Terminal 2**, you can inspect the state of the queue.

**Check Overall Status:**
```bash
python queuectl.py status
```
**Output:**
```
Fetching job status...

--- Job Status ---
Pending:   0
Processing: 0
Completed: 1
Dead (DLQ): 1
--------------------
...
```

**List Completed Jobs:**
```bash
python queuectl.py list completed
```
**Output:**
```
Fetching 'completed' jobs...

--- COMPLETED Jobs (1) ---
  ID: job-1
     Command: echo 'Hello from Job 1'
     Attempts: 0
     Updated: ...
--------------------
```

**List Dead-Letter-Queue (DLQ) Jobs:**
```bash
python queuectl.py dlq
```
**Output:**
```
Fetching 'dead' (DLQ) jobs...

--- Dead Letter Queue (DLQ) (1) ---
  ID: fail-job
     Command: exit 1
     Attempts: 3
     Updated: ...
--------------------
```

---

## 🏛️ Architecture Overview

* **Persistence:** Uses Python's built-in `sqlite3` module. All jobs and states are stored in a single `queue.db` file, requiring no external database server.
* **Job Lifecycle:** `pending` -> `processing` -> (`completed` or `failed`). A `failed` job is moved back to `pending` with an increased `attempts` count and a delayed `next_run_time`.
* **Concurrency (Robustness):** To prevent race conditions, the worker fetches jobs using a `BEGIN IMMEDIATE` database transaction. This places an immediate write-lock on the database, allowing the worker to atomically `SELECT` a job and `UPDATE` its state to `processing`. This guarantees that no other worker process can select the same job.

---

## ⚖️ Assumptions & Future Improvements

This solution implements the core engine and all required features for a robust single-worker system. Given the time constraints, the following features were considered but not implemented:

* **True Parallel Workers:** The `worker start --count 3` command is parsed, but this version runs a single-process loop. True parallel processing would be the next major feature, implemented using Python's `multiprocessing` library.
* **Graceful Shutdown (`worker stop`):** Workers are currently stopped with `Ctrl+C` (which is graceful). A `worker stop` command from a separate terminal would require inter-process communication (e.g., using PID files or signals) to tell the running worker process to stop.
* **Global Configuration:** Job configuration (like `max_retries`) is set per-job on enqueue. A `config` command to manage global defaults (e.g., in a `config.json`) was outside the scope of this initial version.



## Contact

* **Name:** Charith Koka
* **Email:** [jnanacharithkoka@gmail.com]
