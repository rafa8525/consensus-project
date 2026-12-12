# Offline evidence checks

Run the three unittest suites in their own directories with python3 -B -m unittest. From this directory run python3 -B qa_check.py and python3 -B audit/lab.py. All fixtures are offline. The authorization veto is an additional rejection mechanism only. Never use its output to grant access.

## Monitoring handoff

Once authorized, use an external read-only scheduler to fetch the main branch history for logs/system/pythonanywhere_health.json. Pin each report to its commit, verify publication order and completeness, and supply a JSON array of snapshots oldest first to python3 -B audit/window.py REPORTS.json. Keep the shortest suffix covering at least seven days. Do not omit intervening failures. Retain commit IDs and exit codes separately. Do not publish raw reports. Exit 1 indicates unusable evidence, 2 a failed window and 0 a sampled healthy window. No schedule is active here.

A daily cadence with a conservative 24-hour maximum sample gap is assumed. The monitor rejects duplicates, future reports, short windows and stale endpoints. The caller must supply authenticated complete history and reliable time. Passing this check cannot rule out outages between reports, certify incident recovery or authorize deployment.

## Baseline replay

30 main reports ending at f2f20b997f76c8645f1af9f4046e3cc124d13ffe and starting at 762f3ab71e1a488468adfa3d0184a68d9caf0b42 covered 644228.78 seconds. Noncurrent counts in order ACS-01 through ACS-05 were 0, 0, 30, 30 and 2. No gap exceeded 24 hours. The offline replay correctly returned exit 2. This historical result is separate from CI test success.
