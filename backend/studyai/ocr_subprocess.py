"""RapidOCR runner executed as a child process (memory isolation).

RapidOCR/onnxruntime peaks at ~425-530 MB RSS per engine instance
(measured locally), which exceeds Render Free's 512 MiB container
limit when combined with the web + worker processes. Running it in a
short-lived child means the OS reclaims that memory on exit and, if
the child is OOM-killed, only this page's OCR fails (the caller marks
the page unreadable) instead of killing the whole container.
Thread counts are pinned to 1 before any native library loads, and
the page image is downscaled (max side 1600px) before OCR.
"""
import os
import sys
import tempfile

for _var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
             "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_var, "1")


def main(argv):
    if len(argv) != 2:
        return 3
    # Sacrificial child: if the cgroup OOM killer must choose, it takes
    # this process (424 MB RSS) rather than the web/worker parents.
    try:
        with open("/proc/self/oom_score_adj", "w") as fh:
            fh.write("1000")
    except OSError:
        pass
    image_path = argv[1]
    try:
        from PIL import Image
        from rapidocr_onnxruntime import RapidOCR
    except Exception:
        return 3
    tmp_path = None
    try:
        with Image.open(image_path) as im:
            im.thumbnail((1600, 1600))
            fd, tmp_path = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            im.convert("RGB").save(tmp_path)
        result, _elapsed = RapidOCR(
            global_use_cls=False, det_limit_side_len=800, det_limit_type="max",
        )(tmp_path)
    except Exception:
        return 3
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    if result:
        sys.stdout.write("\n".join(str(item[1]) for item in result if len(item) >= 2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
