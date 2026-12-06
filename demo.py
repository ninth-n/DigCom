#!/usr/bin/env python3
"""Demo helper for our 802.11a receiver, for Linux and Windows.

It checks the setup, opens our flowgraphs in GNU Radio Companion so values can be changed live,
follows the live capture in Wireshark, and reruns the parameter comparisons on a recording.

Run it from the repository with the Python that has GNU Radio:
    Linux:    python3 demo.py
    Windows:  C:\\Radioconda\\python.exe demo.py
The course recordings are never in the repository: each of us keeps them locally. The helper
looks for them (see find_recordings), asks for the folder if it can't find them, and remembers
the answer on that computer. --recordings FOLDER chooses another folder.

Every GRC session opens a copy of the flowgraph in demo-runs/ (ignored by Git), so changing and
saving values during the demo never changes the repository's files.
"""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parent
RUNS = REPO / "demo-runs"
SAVED_RECORDINGS = RUNS / "recordings-folder.txt"   # this computer's choice, ignored by Git
WIKI_FLOWCHART = "https://github.com/ninth-n/DigCom/wiki#receiver-flowchart-what-we-can-change"
RECORDING_FILES = {
    "ch36": "Sample1_20MHz_Channel36.bin",
    "ch6": "Sample2_20MHz_Channel6.bin",
    "ch100": "Sample3_20MHz_Channel100.bin",
}
PLOTS = [  # picture, and the title of its page in the PDF
    ("experiments/guide/plots/fig2_nwin.png",
     "Window size Nwin: autocorrelation coefficient of one frame (course guide, week 1)"),
    ("experiments/guide/plots/fig3_matched_filter.png",
     "Matched filter output for one frame (course guide, week 4)"),
    ("experiments/frame_analyser/plots/recordings_snr_by_encoding.png",
     "Frame Analyser: SNR by encoding on the course recordings"),
    ("experiments/frame_analyser/plots/recordings_channel_response.png",
     "Frame Analyser: channel response across subcarriers, course recordings"),
    ("experiments/frame_analyser/plots/impulse_response.png",
     "Frame Analyser: median power delay profile of the recordings"),
    ("experiments/frame_analyser/plots/live_gain_frames_and_snr.png",
     "Frame Analyser live on the Pluto: frames and SNR against gain"),
]
# Each comparison: title, recording, settings to run one after the other, seconds before giving up.
COMPARISONS = [
    ("Threshold: 0.56 (ours), 0.20 (too low, takes about 30 s), 0.80 (above the 0.75 plateau)",
     "ch36", ["threshold=0.56", "threshold=0.2", "threshold=0.8"], 120),
    ("Window Nwin: 48 (ours), 16 (plateau only reaches 16/32 = 0.5, below the threshold)",
     "ch36", ["window=48", "window=16"], 60),
    ("Sync Long length: 320 (ours), 432 (too long: the receiver stalls)",
     "ch100", ["sync_length=320", "sync_length=432"], 20),
]


def mark(symbol, plain):
    """The symbol if this console can print it, otherwise plain text (some Windows consoles can't)."""
    try:
        symbol.encode(sys.stdout.encoding or "ascii")
        return symbol
    except UnicodeEncodeError:
        return plain


DONE, FAILED = mark("\u2713", "[ok]"), mark("\u2717", "[x]")   # check mark and cross
# GRC is started through its own Python module, so the same command works on both systems.
GRC_MAIN = "import sys; from gnuradio.grc.main import main; sys.exit(main())"
# Run in a separate Python, so a missing module is reported instead of stopping this menu.
CHECK_MODULES = """
import importlib, sys
done, failed = sys.argv[1], sys.argv[2]
missing = False
for name in ("gnuradio.gr", "gnuradio.grc.main", "gnuradio.iio", "ieee802_11", "frame_analyser"):
    try:
        importlib.import_module(name)
        print("  " + done + " " + name)
    except Exception as error:
        print("  " + failed + " " + name + " (" + str(error) + ")")
        missing = True
sys.exit(1 if missing else 0)
"""


def has_recordings(folder):
    return all((Path(folder) / file).exists() for file in RECORDING_FILES.values())


def find_recordings(chosen):
    """The folder with the three recordings: the one given with --recordings, then CDIG_RECORDINGS,
    then the folder remembered on this computer, then recordings/ in or next to the repository.
    If none has them, ask once and remember the answer."""
    saved = SAVED_RECORDINGS.read_text(encoding="utf-8").strip() if SAVED_RECORDINGS.exists() else None
    candidates = [chosen, os.environ.get("CDIG_RECORDINGS"), saved,
                  REPO / "recordings", REPO.parent / "recordings"]
    for folder in candidates:
        if folder and has_recordings(folder):
            found = Path(folder).resolve()
            break
    else:
        answer = input("Folder with the three course recordings (Enter to skip): ").strip().strip('"')
        if not (answer and has_recordings(answer)):
            print(FAILED + " Recordings not found: options 2 and 4 need them.")
            return REPO / "recordings"
        found = Path(answer).resolve()
    if str(found) != saved:
        RUNS.mkdir(exist_ok=True)
        SAVED_RECORDINGS.write_text(str(found), encoding="utf-8")
    return found


def environment(recordings):
    """Environment for every GNU Radio program we start: our blocks and the recordings folder."""
    env = dict(os.environ)
    blocks = str(REPO / "blocks")
    env["GRC_BLOCKS_PATH"] = blocks
    env["PYTHONPATH"] = blocks + os.pathsep + env.get("PYTHONPATH", "")
    env["CDIG_RECORDINGS"] = str(recordings)
    if os.name == "nt":
        # Radioconda's libraries must be on PATH, and the FFT cache needs a path without accents.
        prefix = Path(sys.prefix)
        env["PATH"] = os.pathsep.join(
            [str(prefix), str(prefix / "Library" / "bin"), str(prefix / "Scripts"), env.get("PATH", "")])
        env["XDG_CACHE_HOME"] = str(Path(tempfile.gettempdir()) / "cdig-grc-cache")
    return env


def find_pluto():
    """Address of the Pluto, or None. Its IIO server listens on TCP port 30431."""
    for uri, host in (("ip:pluto.local", "pluto.local"), ("ip:192.168.2.1", "192.168.2.1")):
        try:
            socket.create_connection((host, 30431), timeout=1).close()
            return uri
        except OSError:
            pass
    return None


def wireshark_problem():
    """Why real-time Wireshark can't work here, or None. On Linux, Wireshark reads the stream
    through dumpcap, which only members of the wireshark group may run."""
    wireshark = find_wireshark()
    if os.name == "nt" or wireshark is None:
        return None
    dumpcap = Path(wireshark).resolve().parent / "dumpcap"   # installed next to Wireshark
    if dumpcap.exists() and not os.access(dumpcap, os.X_OK):
        return ("this user can't run dumpcap: add it to the wireshark group "
                "(sudo usermod -aG wireshark $USER), then log out and in")
    return None


def find_wireshark():
    found = shutil.which("wireshark")
    windows_default = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Wireshark" / "Wireshark.exe"
    if not found and windows_default.exists():
        found = str(windows_default)
    return found


def new_run_folder():
    """A new folder for one GRC session, named by date and time plus a few random letters."""
    RUNS.mkdir(exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"), dir=RUNS))


def open_in_grc(flowgraph, folder, env, replace=None):
    """Copy a flowgraph into the run folder (changing one value if asked) and open it in GRC.
    GRC's own terminal messages go to grc.log there, so they don't break into the menu. The
    flowgraph's output (the Frame Analyser's summary) still shows in GRC's console panel."""
    text = (REPO / flowgraph).read_text(encoding="utf-8")
    if replace:
        text = text.replace(*replace)
    copy = folder / flowgraph
    copy.write_text(text, encoding="utf-8")
    log = open(folder / "grc.log", "w")
    return subprocess.Popen([sys.executable, "-c", GRC_MAIN, str(copy)], cwd=str(folder), env=env,
                            stdout=log, stderr=subprocess.STDOUT)


def follow_capture(pcap, grc, wireshark):
    """Feed the capture file to Wireshark while it grows, so frames appear as they are decoded.
    Wireshark reads the stream from its standard input ("-i -"), so no named pipe is needed."""
    shark, sent = None, 0
    while grc.poll() is None:                    # until GRC is closed
        size = pcap.stat().st_size if pcap.exists() else 0
        if size < sent:                          # F6 again: the flowgraph started a new file
            stop_feeding(shark)                  # the old window keeps its frames
            shark, sent = None, 0
        if size > sent:
            if shark is None:
                log = open(pcap.parent / "wireshark.log", "w")   # its messages, away from the menu
                shark = subprocess.Popen([wireshark, "-k", "-i", "-"], stdin=subprocess.PIPE,
                                         stdout=log, stderr=subprocess.STDOUT)
                print("\n" + DONE + " Wireshark opened: the frames appear as they are decoded.")
            with open(pcap, "rb") as capture:
                capture.seek(sent)
                data = capture.read(size - sent)
            try:
                shark.stdin.write(data)
                shark.stdin.flush()
            except OSError:                      # Wireshark was closed
                stop_feeding(shark)              # drop what is left in the pipe, quietly
                return
            sent += len(data)
        time.sleep(0.2)
    stop_feeding(shark)


def stop_feeding(shark):
    """Tell Wireshark the capture has ended. Nothing to do if it was already closed."""
    if shark is None:
        return
    try:
        shark.stdin.close()
    except OSError:
        pass


def count_frames(recording, settings, timeout, env):
    """Run the receiver without a GUI on a recording. Returns "done", "stalled" or "failed", and the answer."""
    command = [sys.executable, str(REPO / "experiments" / "guide" / "rx_chain.py"), recording, *settings]
    start = time.time()
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "stalled", "no answer after %d s: the receiver stalled" % timeout
    if result.returncode != 0:
        return "failed", "failed: " + (result.stderr.strip().splitlines() or ["no message"])[-1]
    return "done", "%s frames (%.0f s)" % (result.stdout.strip().splitlines()[-1], time.time() - start)


def check_setup(recordings, env):
    print("\nPython: " + sys.executable)
    print("GNU Radio and our blocks:", flush=True)   # before the child Python prints
    modules_ok = subprocess.run([sys.executable, "-c", CHECK_MODULES, DONE, FAILED], env=env).returncode == 0
    print("Recordings in " + str(recordings) + ":")
    recordings_ok = has_recordings(recordings)
    for file in RECORDING_FILES.values():
        print("  %s %s" % (DONE if (recordings / file).exists() else FAILED, file))
    pluto = find_pluto()
    print("Pluto:")
    print("  " + (DONE + " " + pluto if pluto else FAILED + " not found (connect it by USB)"))
    wireshark, problem = find_wireshark(), wireshark_problem()
    print("Wireshark:")
    if wireshark and not problem:
        print("  " + DONE + " " + wireshark)
    else:
        print("  " + FAILED + " " + (problem or "not found"))
    return modules_ok and recordings_ok and bool(pluto) and bool(wireshark) and not problem


def started(grc, folder, what):
    """Tell whether GRC is still open two seconds after starting: if something is missing, it closes
    at once. Then the end of its log is shown, since its messages no longer reach the terminal."""
    time.sleep(2)
    if grc.poll() is None:
        print(DONE + " " + what)
        return True
    log = folder / "grc.log"
    print(FAILED + " GRC closed straight away. The end of " + str(log) + ":")
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]:
        print("    " + line)
    return False


def recording_receiver(env):
    folder = new_run_folder()
    env = dict(env, CDIG_CSV=str(folder / "frames.csv"))
    grc = open_in_grc("wifi_rx_recording.grc", folder, env)
    print()
    if not started(grc, folder, "GRC opened the recording receiver (a copy in %s)." % folder):
        return False
    print("  Recording:          'recording' parameter (0 = ch36, 1 = ch6, 2 = ch100)")
    print("  Threshold:          double-click WiFi Sync Short (ours: 0.56)")
    print("  Window Nwin:        the window_size variable (ours: 48)")
    print("  Sync Long length:   the sync_length variable (ours: 320)")
    print("  Equalizer:          drop-down in the running window (LS, LMS, Linear Comb, STA)")
    print("Press F6 to run. When the recording ends, press Stop: the Frame Analyser prints its")
    print("summary in GRC's console and writes frames.csv in that folder (each F6 overwrites it).")
    return True


def live_receiver(env):
    uri = find_pluto()
    if uri is None:
        print("\n" + FAILED + " The Pluto was not found. Connect it by USB and wait until it is ready.")
        return False
    # Ask about Wireshark before opening GRC, so GRC's window doesn't cover the question.
    wireshark = find_wireshark()
    print()
    if wireshark is None or wireshark_problem():
        print(FAILED + " No real-time Wireshark: " + (wireshark_problem() or "Wireshark was not found."))
        follow = False
    else:
        follow = input("Show the frames in Wireshark in real time? [Y/n] ").strip().lower() != "n"
    folder = new_run_folder()
    env = dict(env, CDIG_LIVE_RUN=str(folder))
    grc = open_in_grc("wifi_rx_pluto_analyser.grc", folder, env,
                      replace=("value: ip:pluto.local", "value: " + uri))
    if not started(grc, folder, "GRC opened the live receiver on %s (a copy in %s)." % (uri, folder)):
        return False
    print("In the running window: gain slider, channel and equalizer drop-downs.")
    print("Press F6 to run. frames.csv and frames.pcap are written in that folder.")
    if follow:
        # Not a daemon thread: quitting the menu still feeds Wireshark until GRC is closed.
        threading.Thread(target=follow_capture, args=(folder / "frames.pcap", grc, wireshark)).start()
        print("Wireshark opens after F6, when the capture starts.")
    print("The capture can show nearby devices' addresses: don't publish it or screenshots of it.")
    return True


def compare(env):
    print()
    for number, (title, _, _, _) in enumerate(COMPARISONS, 1):
        print("  %d  %s" % (number, title))
    print("  c  Choose the recording and values yourself")
    choice = input("Which? ").strip().lower()
    if choice == "c":
        recording = input("Recording (ch36, ch6 or ch100): ").strip()
        values = input("Values, e.g. threshold=0.4 window=32 sync_length=320: ").split()
        if recording not in RECORDING_FILES:
            print(FAILED + " Unknown recording.")
            return None
        runs, timeout = [values], 120
    elif choice.isdigit() and 1 <= int(choice) <= len(COMPARISONS):
        _, recording, settings, timeout = COMPARISONS[int(choice) - 1]
        runs = [[setting] for setting in settings]
    else:
        return None
    print("Recording %s, everything else at our defaults." % recording)
    errors = 0
    for values in runs:
        label = " ".join(values) or "defaults"
        print("  %-28s ..." % label, end=" ", flush=True)
        outcome, answer = count_frames(recording, values, timeout, env)
        print((DONE if outcome == "done" else FAILED) + " " + answer)
        errors += outcome == "failed"      # a stall is a result we show, not an error
    print((FAILED + " Comparison finished with errors.") if errors else (DONE + " Comparison finished."))
    return errors == 0


def open_with_system(target):
    """Open a file or web page with the computer's default program. Its messages (KDE prints
    many) are thrown away so they don't break into the menu."""
    if os.name == "nt":
        os.startfile(target)
    elif shutil.which("xdg-open"):
        subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(target)


def open_plots():
    """Put our plots in one PDF, one page each with a title, and open it. Without Matplotlib,
    open the pictures one by one instead."""
    try:
        import matplotlib
        matplotlib.use("Agg")                      # draw into files only, never a window
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages
    except ImportError:
        for plot, _ in PLOTS:
            open_with_system(str(REPO / plot))
        print(DONE + " Opened %d plots (Matplotlib not found, so no PDF)." % len(PLOTS))
        return True
    # A new folder each time: on Windows a PDF still open in a viewer can't be overwritten.
    pdf_path = new_run_folder() / "plots.pdf"
    with PdfPages(pdf_path) as pdf:
        for plot, title in PLOTS:
            page = plt.figure(figsize=(11.69, 8.27))  # A4 landscape, in inches
            page.suptitle(title, fontsize=14)
            picture = page.add_axes([0.03, 0.03, 0.94, 0.86])
            picture.imshow(plt.imread(REPO / plot))
            picture.axis("off")
            pdf.savefig(page)
            plt.close(page)
    open_with_system(str(pdf_path))
    print(DONE + " Opened our %d plots in one PDF: %s" % (len(PLOTS), pdf_path))
    return True


def open_flowchart():
    open_with_system(WIKI_FLOWCHART)
    print(DONE + " Opened the flowchart in the browser.")
    return True


def main():
    parser = argparse.ArgumentParser(description="Demo helper for the 802.11a receiver.")
    parser.add_argument("--recordings", help="folder with the three course recordings")
    args = parser.parse_args()
    recordings = find_recordings(args.recordings)
    env = environment(recordings)
    menu = {
        "1": ("Check the setup", lambda: check_setup(recordings, env)),
        "2": ("Recording receiver in GRC: change threshold, window, Sync Long length", lambda: recording_receiver(env)),
        "3": ("Live receiver in GRC with the Pluto, and Wireshark in real time", lambda: live_receiver(env)),
        "4": ("Compare values on a recording (frame counts, no GUI)", lambda: compare(env)),
        "5": ("Open the receiver flowchart on the wiki", open_flowchart),
        "6": ("Open our result plots (one PDF)", open_plots),
    }
    status = {}                    # option -> mark, for the steps already done in this session
    width = max(len(title) for title, _ in menu.values())
    while True:
        print("\n802.11a receiver demo")
        for key, (title, _) in menu.items():
            print("  %s  %-*s  %s" % (key, width, title, status.get(key, "")))
        print("  q  Quit (GRC and Wireshark stay open; a live Wireshark view keeps updating until GRC closes)")
        try:
            choice = input("> ").strip().lower()
        except (EOFError, KeyboardInterrupt):   # Ctrl+D or Ctrl+C at the menu: quit
            print()
            break
        if choice == "q":
            break
        if choice in menu:
            try:
                worked = menu[choice][1]()
            except KeyboardInterrupt:          # Ctrl+C during a step: back to the menu
                print("\n" + FAILED + " Stopped.")
                worked = False
            if worked is not None:     # None: nothing was run (e.g. went back from a submenu)
                status[choice] = DONE if worked else FAILED


if __name__ == "__main__":
    main()
