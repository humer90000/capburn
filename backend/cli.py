import sys

from backend.run_job import make_captions
from backend.store import load


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python -m backend.cli video.mp4 [out.mp4]")
        return 2
    src = argv[0]
    if len(argv) > 1:
        dst = argv[1]
    else:
        root, ext = os_split(src)
        dst = root + "-caps" + (ext or ".mp4")
    def _print(pct, stage):
        print("%s %d%%" % (stage, int(pct)), flush=True)

    try:
        _saved, opener = make_captions(src, load(), dst, on_progress=_print)
    except FileNotFoundError:
        print("no file:", src)
        return 1
    print(dst)
    if opener:
        print(opener)
    return 0


def os_split(path):
    import os

    return os.path.splitext(path)


if __name__ == "__main__":
    raise SystemExit(main())
