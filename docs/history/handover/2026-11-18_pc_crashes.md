# PC crashes 2026-11-18 (written by the dbvf_marker_compare session)
User instruction: no GPU work until the crash logs are vetted.
- Crash 1: 18:38:59, bugcheck 0x00020001 HYPERVISOR_ERROR (0x28, 0x1, 0x29b92701, 0xfc810000); minidump C:\Windows\Minidump\111826-17265-01.dmp (needs admin to analyse).
- Crash 2: between ~18:42 and 18:51, no bugcheck code, no dump (hard hang/power-off).
- No WHEA-Logger and no nvlddmkm (NVIDIA) events. Intel Dynamic Tuning user-mode driver crashed right after boot. Previous unclean reboot: 2026-11-06 14:38.
- Machine: MSI Raider 18 HX AI A2XWIG, Core Ultra 9 285HX, BIOS E1824IMS.317 (2026-04-08), VBS/HVCI on.
- marker_compare activity at those times: single-process CPU Python (numpy/OpenCV/pupil-apriltags), no torch/CUDA ever. A 20-process CPU sweep ran 18:4x without crashing.
- dbvf_beacon_detect files (gpu_detect, train_learned, stat_detector) were also being edited/run in the same window.

## 19:02 near-crash scan (marker_compare session)
- System commit charge 42.5 GB of a 43.3 GB limit (31 GB RAM + pagefile); 6.5 GB physical free.
- Sole large consumer: PID 12776, 12.1 GB working set, 430 s CPU, started 18:54:33:
  `dbvf_beacon_detect\.venv\Scripts\python.exe -I -u models/train_learned.py %TEMP%/beacon-work --configs fastonly --name learned-base` (under nohup).
- No new Kernel-Power/WHEA/bugcheck/GPU-driver events since the 18:51 reboot.
- marker_compare has NO process running (its venv is Python 3.11; that job is 3.14). Paused until the user decides.
- Likely mechanism for the hang without a dump (crash 2): commit/memory exhaustion. Crash 1 (HYPERVISOR_ERROR) unexplained without admin dump analysis.
