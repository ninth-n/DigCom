# Threshold demonstration on Windows

Use the course recording Sample 1 (channel 36, 5180 MHz) and the
[recording receiver instructions](WINDOWS.md). No radio is needed.

1. Launch `wifi_rx_recording.grc` with `open_recording_receiver.ps1`. Set
   **Recording** to `0` and choose a new CSV path for the first run.
2. Open **WiFi Sync Short** and show **Threshold** at `0.56`. Press F6.
   When playback has finished, close the receiver window so Frame Analyser
   closes the CSV and prints its total.
3. Relaunch Companion with a different `-CsvPath`. Change only **Threshold**
   to `0.20`, then press F6. Practise on a local copy alongside the original
   if saving the modified flowgraph. Leave the repository default at `0.56`.
4. Show the recorded BPSK plots side by side. The live constellation changes
   as the recording plays, so use the saved plots for the comparison.

| Threshold | Candidate starts in the offline sweep | CRC-valid frames |
| --- | ---: | ---: |
| 0.56 | 4,361 | 648 |
| 0.20 | 262,168 | 60 |

The Frame Analyser's terminal summary and CSV report CRC-valid frames. The
candidate-start counts come from the separate
[offline experiment](../results.md). Keep the recording, 20 MS/s sample rate,
48-sample correlation window, Sync Long length 320 and LS equalizer fixed.

## What to say

WiFi Sync Short looks for the repeating short training symbols at the start of
a frame. Lowering its correlation threshold let many more candidates through.
On this recording it also reduced the final number of valid frames from 648
to 60. The BPSK plots show the symbols selected under each setting. Those sets
can include different frames, so the plots do not track the same frame's
constellation under two settings.

The low-threshold run can take longer. If demo time is short, show the saved
[plots and counts in the Wiki](https://github.com/ninth-n/DigCom/wiki#detection-threshold-and-bpsk-constellations).
