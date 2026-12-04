# Remember picked jobs

The daily list must never show the same job twice. The ranker keeps a small
memory of the jobs it has picked, skips them on later days, and forgets them
after 60 days. [ADR 0006](../decisions/0006-remember-picks-in-actions-cache.md)
explains why it works this way. Picks are only remembered after the
[daily email](daily-email.md) is sent.

## What's stored

One JSON file holds the SHA-256 hash of each picked job's ID and the date it
was first picked:

```json
{
 "version": 1,
 "seen": {
  "176aea753a9533859cd0d97fe0523533db21ecc60f32f2047371848f66b982ce": "2026-12-04"
 }
}
```

The file holds no titles, links, companies, or other job data. A hash can't be
turned back into a job ID. The ranker only needs to know whether it has seen a
hash before.

The hashes aren't secret, though. Job IDs are public, so anyone can hash a
posting's ID and check whether it's in the file. That shows which public jobs
were picked for a public profile, but it doesn't republish any job.

## How a run uses the memory

The [daily collection](daily-collection.md) workflow:

1. **Restores** the newest memory from the GitHub Actions cache.
2. **Collects** today's jobs.
3. **Ranks** them with `--seen`. The ranker only reads the memory:
    1. Drops hashes older than 60 days.
    2. Skips every job whose hash is already stored. These jobs are counted as
       `already picked` and can't be picks, worth checking, or near misses
       again.
    3. Picks the best of the remaining jobs.
4. **Sends** the [daily email](daily-email.md).
5. **Remembers** today's picks, only if the email was sent:
   `ranker/seen_jobs.py` adds their hashes with today's date.
6. **Saves** the memory to the cache under a new key.

If the email fails, steps 5 and 6 don't run. Today's picks aren't remembered,
so the next run can pick them again.

Jobs worth checking and near misses aren't remembered, so they can appear
again the next day.

### Why each run saves a new cache

GitHub doesn't let you change a saved cache. Each run saves a new one named
`seen-jobs-<run ID>-<attempt>`. The next run asks for the newest cache whose
name starts with `seen-jobs-`. GitHub removes caches that haven't been used for
7 days, so the old copies clean themselves up.

## Run it on your computer

To use a memory file on your computer, rank with `--seen` and `--out`, and
then add the picks to the memory:

```bash
python3 ranker/rank_jobs.py data/jobs-2026-12-04.json --seen data/seen-jobs.json --out data/picks.json
python3 ranker/seen_jobs.py --seen data/seen-jobs.json --picks data/picks.json
```

Keep the file in `data/`, which isn't committed. The file on your computer and
the one in the Actions cache are separate: running the ranker on your
computer doesn't change what the daily workflow remembers.

## If the memory is lost

The cache can disappear: no run for 7 days, GitHub removes it to make room, or
someone deletes it. The next run then starts with an empty memory and doesn't
fail. Jobs still in the collector's two-day window may be picked again, so the
list can repeat a few jobs for a day or two. That's an accepted risk.

To start over on purpose, delete the caches:

1. On GitHub, open the repository and click **Actions**.
2. In the sidebar, click **Caches**.
3. Delete every cache whose name starts with `seen-jobs-`.

## Check the memory

The run summary of the [daily collection](daily-collection.md#check-a-run)
shows how many jobs were skipped as already picked and how many picked jobs
are remembered. If **Picked jobs remembered** drops to the number of today's
picks, the memory was lost before this run.

## Known limits

- The same job on two boards has two IDs. If the collector keeps a different
  copy on another day, the job can be picked again.
- The memory belongs to one profile. Supporting many users needs one memory
  per user, for example by hashing the profile name with the job ID.
- When profiles become private, the hashes need a secret key, or the memory
  needs private storage (see ADR 0006).
