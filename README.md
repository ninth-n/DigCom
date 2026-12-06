# DigCom

Master's 1st year - Digital Communications

An IEEE 802.11a receiver on the ADALM-Pluto SDR, using GNU Radio. Project documentation is in the [Wiki](https://github.com/ninth-n/DigCom/wiki).

**Status:** the receiver is our chosen starting point, built on `gr-ieee802-11` by other authors (see "Credits and licence"). Our work adapts it to the Pluto and builds experiments and additions on top of it.

## Contents

| Path | What it is |
| --- | --- |
| `Spectrum Analyzer.grc` | Spectrum analyzer flowgraph for the Pluto, built following the course tutorial |
| `wifi_rx_pluto.grc` | Wi-Fi receiver for the Pluto, adapted from `examples/wifi_rx.grc` of `gr-ieee802-11` |
| `captures/wifi-rx-pluto-2026-11-03-masked.pcapng` | Frames we captured with the receiver through Wireshark, masked for publication. Wireshark flags 198 of them as malformed because of the masking; see the Wiki |
| `demo.py` | Demo helper for Linux and Windows: setup check, receivers opened in GRC, real-time Wireshark, parameter comparisons (see "Demo helper") |
| `blocks/` | Our Frame Analyser block (`frame_analyser.py`) and its GNU Radio Companion definition: per-frame SNR, frequency offset and channel response, statistics per encoding, CSV log. Never reads addresses or payloads |
| `experiments/frame_analyser/` | Scripts that run the receiver with the Frame Analyser on the course recordings or the Pluto, plot the results and compute impulse responses; results and plots |
| `experiments/guide/` | Experiments for the course guide (window size, frames close together, frequency offset, Sync Long length and delay, narrowband tone, matched filter); results and plots |
| `deps/gr-ieee802-11` | Third-party 802.11 receiver blocks used by the receiver (submodule, not our work) |
| `deps/gr-foo` | Third-party helper blocks for the receiver, including the Wireshark connector (submodule, not our work) |

## Setup

Install the dependencies. On Debian 13:

```bash
sudo apt install gnuradio-dev cmake g++ git pkg-config pybind11-dev python3-pybind11 \
  liblog4cpp5-dev libspdlog-dev libfmt-dev libgmp-dev libmpfr-dev libboost-all-dev \
  libfftw3-dev libsndfile1-dev libvolk-dev libiio-dev libiio-utils libad9361-dev wireshark
```

Then clone and build:

```bash
git clone --recurse-submodules https://github.com/ninth-n/DigCom
cd DigCom
for m in deps/gr-foo deps/gr-ieee802-11; do
  cmake -S $m -B $m/build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build $m/build -j"$(nproc)" \
    && sudo cmake --install $m/build \
    && sudo ldconfig \
    || break
done
```

Tested with GNU Radio 3.10.12 on Debian 13. Open `wifi_rx_pluto.grc` in GNU Radio Companion with the Pluto connected. Decoded frames are printed to the console and saved to `/tmp/wifi.pcap`, which each run overwrites and which can be opened in Wireshark.

To watch frames in Wireshark in real time, replace the file with a named pipe and start Wireshark before the flowgraph (the flowgraph waits for it). Your user must be in the `wireshark` group:

```bash
rm -f /tmp/wifi.pcap && mkfifo /tmp/wifi.pcap
wireshark -k -i /tmp/wifi.pcap
```

The Pluto sustains about 6.5 Msps over USB, less than the 20 Msps Wi-Fi needs, so the console shows overflows (`O`) and some frames are lost.

## Demo helper

`demo.py` gathers what we show in the demonstration in one menu: a setup check, the recording and live receivers opened in GNU Radio Companion (so values can be changed and rerun), the live capture followed in Wireshark in real time, frame-count comparisons on a recording (threshold, window, Sync Long length), the flowchart on the Wiki and our plots. Run it from the repository with the Python that has GNU Radio:

```bash
python3 demo.py                              # Linux
C:\Radioconda\python.exe demo.py             # Windows
```

The course recordings stay on each computer, never in the repository. The helper looks for them in `CDIG_RECORDINGS`, then in `recordings/` inside or next to the repository; if they aren't there it asks for the folder once and remembers it on that computer (`--recordings FOLDER` picks another). GRC opens a copy of each flowgraph in `demo-runs/` (ignored by Git), so the repository's flowgraphs stay unchanged. On Linux, real-time Wireshark needs the user in the `wireshark` group; the setup check says so.

## Frame Analyser block

GNU Radio Companion finds the block if started with the `blocks/` folder on both paths:

```bash
GRC_BLOCKS_PATH=$PWD/blocks PYTHONPATH=$PWD/blocks gnuradio-companion
```

Add **Frame Analyser** (category CDIG) and connect WiFi Decode MAC's `out` port to its `frames` input.

## Experiments on the course recordings

The course recordings are too big for the repository. Put them in `recordings/` (ignored by Git), or set `CDIG_RECORDINGS` to their folder, then for example:

```bash
cd experiments/guide && python3 rx_chain.py ch100            # frames decoded: 411
python3 sweeps.py cfo                                         # writes results/cfo.csv
```

## Credits and licence

The receiver is the work of Bastian Bloessl and contributors: [gr-ieee802-11](https://github.com/bastibl/gr-ieee802-11) and [gr-foo](https://github.com/bastibl/gr-foo), described in:

> B. Bloessl, M. Segata, C. Sommer and F. Dressler, "An IEEE 802.11a/g/p OFDM Receiver for GNU Radio", SRIF '13. https://doi.org/10.1145/2491246.2491248

Both are licensed under the GNU GPL v3 and are included here unmodified, as submodules with their own licence files. `wifi_rx_pluto.grc` is derived from `wifi_rx.grc` and is also licensed under the GPL v3 (`LICENSES/GPL-3.0.txt`). Changes made on 2026-11-03: replaced the USRP source with a PlutoSDR source, removed `lo_offset`, changed the sample rate, frequency and gain defaults, and enabled the Wireshark output with append mode turned off.

`wifi_rx_pluto.grc` was generated with AI assistance (Claude Code). See the Wiki for our AI usage declaration.
