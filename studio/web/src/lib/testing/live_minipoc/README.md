# The record `live_minipoc`

What one page gets from the studio server while a real tap reads the MiniPOC loop
(`controller:=trim`, realtime). Made by `scripts/record_live_stream.py page` from
`studio/server/tests/data/live/minipoc.json`; the run and the cut are in
`docs/validation/studio_live.md` section 4. Do not change a file by hand: make it again.

Play it after the record `minipoc` (it ends with the `live_link` "no tap" of a page
that opened with no tap). `t_s` and `since_s` are 0. A step starts at a new state of
the link, at a new epoch, and at the first pose of the command step while paused
(`steps` of the script); the tap link ends after the last step of the stream.

| Step | Name | Messages | States of `live_link` | Epochs and sim time of the poses |
| --- | --- | --- | --- | --- |
| 1 | no plant | 1 live_diagnostics, 1 live_link, 2 live_tree | no plant | - |
| 2 | waiting | 2 live_diagnostics, 2 live_link, 1 live_pose, 1 live_run, 4 live_tree | waiting (waits for the first truth), waiting (waits for the first command) | epoch 0: 0.000 to 0.000 s |
| 3 | running | 7 live_diagnostics, 1 live_link, 35 live_pose, 28 live_run, 28 live_samples, 3 live_tree | running | epoch 0: 0.020 to 3.040 s |
| 4 | paused | 2 live_diagnostics, 1 live_link, 1 live_pose, 1 live_reply, 1 live_run, 1 live_samples, 2 live_tree | paused | epoch 0: 3.045 to 3.045 s |
| 5 | step 4 | 2 live_diagnostics, 2 live_pose, 1 live_reply, 1 live_run, 1 live_samples, 2 live_tree | - | epoch 0: 3.050 to 3.065 s |
| 6 | resumed | 1 live_link, 1 live_reply, 1 live_run, 1 live_tree | waiting (resumed, no step yet) | - |
| 7 | running again | 5 live_diagnostics, 1 live_link, 23 live_pose, 19 live_run, 19 live_samples, 1 live_tree | running | epoch 0: 3.085 to 5.060 s |
| 8 | reset | 2 live_diagnostics, 1 live_pose, 1 live_run, 2 live_tree | - | epoch 1: 0.000 to 0.000 s |
| 9 | waiting in epoch 1 | 1 live_link, 1 live_reply, 1 live_tree | waiting (waits for the first command) | - |
| 10 | running in epoch 1 | 7 live_diagnostics, 1 live_link, 25 live_pose, 19 live_run, 19 live_samples, 4 live_tree | running | epoch 1: 0.020 to 2.060 s |
| 11 | stale | 3 live_link, 3 live_tree | stale (no message for 3 s), stale (no message for 4 s), stale (no message for 5 s) | - |
| 12 | no tap | 1 live_link, 1 live_tree | no tap | - |
