"""One-shot CLI using the same supervised execution and output contract as the API."""

from __future__ import annotations

import argparse
import re
import sys

from .gpu_broker import GpuBrokerLease
from .runtime import DEFAULT_TIMEOUT_SEC, MAX_TIMEOUT_SEC, ExecutionError
from .service import OCRService


def _report_files(batch: dict) -> None:
    results = batch.get("results", [])
    for index, result in enumerate(results, 1):
        label = f"{index}/{len(results)}" if batch.get("ok") else "已完成"
        print(
            f"[{label}] {result['source_file']} -> "
            f"{result['model_id']} | {result['output_files']['md']}",
            flush=True,
        )
    for item in batch.get("skipped_inputs", []):
        reason = {"missing": "文件不存在", "unsupported": "不支持此格式"}.get(item["status"], item["status"])
        print(f"[跳过] {item['path']}（{reason}）", file=sys.stderr)
    if batch.get("failed_input"):
        print(f"[未完成] {batch['failed_input']}", file=sys.stderr)
    partial = batch.get("partial_output_files") or {}
    if partial.get("md"):
        print(f"[部分结果] {partial['md']}", file=sys.stderr)
    for path in batch.get("unprocessed_inputs", []):
        print(f"[未处理] {path}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="localocr", description="本地中文 OCR、版面、表格与公式识别。"
    )
    parser.add_argument("inputs", nargs="+", help="图片、PDF 或目录路径。")
    parser.add_argument(
        "--engine", choices=["auto", "ocr", "vl", "structure"], default="auto"
    )
    parser.add_argument(
        "--model", default=None, help="具体模型 profile；通常保持自动选择。"
    )
    parser.add_argument("--out-dir", default="outputs")
    parser.add_argument("--recursive", action="store_true")
    parser.add_argument("--device", default="auto", help="auto、gpu、cpu，或 GPU 设备号 gpu:N/cuda:N。")
    parser.add_argument("--tmp-dir", default="_pdf_pages")
    parser.add_argument(
        "--timeout-sec",
        type=float,
        default=DEFAULT_TIMEOUT_SEC,
        help="整个请求的执行期限（秒）；失败时终止工作进程并释放租约。",
    )
    parser.add_argument(
        "--no-gpu-probe", action="store_true", help="仅跳过硬件探针，不绕过GPU租约。"
    )
    args = parser.parse_args(argv)
    if not 0 < args.timeout_sec <= MAX_TIMEOUT_SEC:
        parser.error(f"--timeout-sec must be in (0, {MAX_TIMEOUT_SEC:g}]")
    requested_device = args.device.lower()
    if not re.fullmatch(r"auto|cpu|gpu|(?:gpu|cuda):\d+", requested_device):
        parser.error("--device must be auto, cpu, gpu, gpu:N or cuda:N")
    device_policy = requested_device if requested_device in {"auto", "gpu", "cpu"} else "gpu"
    gpu = device_policy != "cpu"
    worker_device = requested_device.replace("cuda:", "gpu:") if ":" in requested_device else "gpu:0"
    service = OCRService(
        device=worker_device if gpu else "cpu",
        tmp_dir=args.tmp_dir,
        probe_on_start=not args.no_gpu_probe and gpu,
        gpu_lease_factory=(lambda _owner: GpuBrokerLease("localocr-cli"))
        if gpu
        else None,
    )
    try:
        response = service.process_inputs(
            args.inputs,
            engine_choice=args.engine,
            device=device_policy,
            model_choice=args.model,
            recursive=args.recursive,
            out_dir=args.out_dir,
            timeout_sec=args.timeout_sec,
        )
        _report_files(response)
        if not response["ok"]:
            print(
                f"[忙碌] {response.get('job_key') or ''}；请查询现有任务，不要重复提交。",
                file=sys.stderr,
            )
            return 3
        print(
            f"[完成] {response['count']} 个结果；{response.get('gpu') or args.device}",
            flush=True,
        )
        return 0
    except Exception as exc:
        context = dict(getattr(exc, "localocr_context", {}))
        if isinstance(exc, ExecutionError):
            context.update(exc.context)
        _report_files(context)
        print(
            f"[失败] {getattr(exc, 'code', type(exc).__name__)}: {exc}",
            file=sys.stderr,
            flush=True,
        )
        return 1
    finally:
        service.close()


if __name__ == "__main__":
    raise SystemExit(main())
