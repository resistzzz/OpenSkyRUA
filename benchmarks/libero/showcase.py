#!/usr/bin/env python3
"""Render charts, a demo animation, and a storyboard from LIBERO reports.

Optional presentation helper for the benchmark integration. It needs
matplotlib and Pillow (both are part of the tested LIBERO stack), plus the
original run logs referenced by the selected report for the demo frames.

Example:
    python benchmarks/libero/showcase.py \
      --report benchmarks/libero/results/<deepseek-report>.json \
      --baseline-report benchmarks/libero/results/<baseline-report>.json \
      --task-id 0 --init-state 0 \
      --output-dir benchmarks/libero/results
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import threading
from pathlib import Path
from typing import Any

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parents[1]
if str(BENCH_DIR) not in sys.path:
    sys.path.insert(0, str(BENCH_DIR))

from metrics import aggregate_results  # noqa: E402

SUCCESS_COLOR = "#2e7d32"
FAILURE_COLOR = "#c62828"
PROVIDER_COLORS = {
    "provider_only": "#4c78a8",
    "overlap": "#f58518",
    "harness_only": "#54a24b",
    "unaccounted": "#9e9e9e",
}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _metrics(report: dict[str, Any]) -> dict[str, Any]:
    metrics = report.get("metrics")
    if isinstance(metrics, dict) and metrics.get("cases") is not None:
        return metrics
    return aggregate_results(report.get("results") or [])


def _short_task_name(instruction: str) -> str:
    match = re.search(r"pick up the (.+?) and place", instruction)
    if match:
        return match.group(1)
    text = re.sub(r"^(pick up|place|put)\s+", "", instruction, flags=re.IGNORECASE)
    return text[:34]


def _provider_label(spec: str) -> str:
    if spec == "deepseek:deepseek-flash":
        return "DeepSeek-V4.1-Flash"
    if spec == "demo:auto":
        return "Scripted control"
    return spec


def _resolve_run_dir(raw: str | None) -> Path | None:
    if not raw:
        return None
    path = Path(raw).expanduser()
    candidates = [path] if path.is_absolute() else [REPO_ROOT / path]
    candidates.append(REPO_ROOT / "benchmarks" / "libero" / "runs" / path.name)
    for candidate in candidates:
        if (candidate / "events.jsonl").is_file():
            return candidate
    return None


def _case_total_tokens(result: dict[str, Any]) -> int:
    usage = result.get("usage") or {}
    value = usage.get("total_tokens")
    if value is None:
        value = int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
    return int(value or 0)


def _build_overview(report: dict[str, Any], baseline: dict[str, Any] | None, output: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9.5,
            "axes.titlesize": 11,
            "axes.labelsize": 9.5,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )

    metrics = _metrics(report)
    tasks = sorted(metrics.get("per_task") or [], key=lambda item: item.get("task_id") or 0)
    instructions = [_short_task_name(task.get("instruction") or "") for task in tasks]
    labels = [f"T{task.get('task_id')} {name}" for task, name in zip(tasks, instructions, strict=True)]
    x = list(range(len(tasks)))
    successes = [int(task.get("successes") or 0) for task in tasks]
    failures = [int(task.get("cases") or 0) - success for task, success in zip(tasks, successes, strict=True)]

    fig, axes = plt.subplots(2, 2, figsize=(14.5, 9.6), constrained_layout=True)
    ci_low, ci_high = metrics.get("success_rate_ci95") or [None, None]
    headline = (
        f"OpenSkyRUA × LIBERO — {metrics.get('cases', 0)} cases with "
        f"{_provider_label(report.get('provider', '-'))}\n"
        f"Task success {metrics.get('successes', 0)}/{metrics.get('cases', 0)} "
        f"({(metrics.get('success_rate') or 0.0) * 100:.1f}%, 95% CI "
        f"{((ci_low or 0.0) * 100):.1f}–{((ci_high or 0.0) * 100):.1f}%)"
    )
    if baseline is not None:
        baseline_metrics = _metrics(baseline)
        headline += (
            f" · scripted control {baseline_metrics.get('successes', 0)}/"
            f"{baseline_metrics.get('cases', 0)}"
        )
    fig.suptitle(headline, fontsize=15, fontweight="bold")

    ax = axes[0, 0]
    ax.bar(x, successes, color=SUCCESS_COLOR, label="success")
    ax.bar(x, failures, bottom=successes, color=FAILURE_COLOR, label="failure")
    ax.set_title("LIBERO task success by task")
    ax.set_ylabel("cases")
    ax.set_ylim(0, max((task.get("cases") or 0 for task in tasks), default=1) + 1.6)
    ax.set_xticks(x, labels, rotation=32, ha="right")
    ax.yaxis.set_major_locator(mticker.MaxNLocator(integer=True))
    for index, task in enumerate(tasks):
        ax.text(
            index,
            (task.get("cases") or 0) + 0.16,
            f"{task.get('successes', 0)}/{task.get('cases', 0)}",
            ha="center",
            va="bottom",
            fontsize=8.5,
        )
    ax.legend(loc="upper right", frameon=False)

    ax = axes[0, 1]
    timing = metrics.get("timings") or {}
    split_fields = [
        ("provider_only_share", "provider-only wait", PROVIDER_COLORS["provider_only"]),
        ("provider_harness_overlap_share", "provider/harness overlap", PROVIDER_COLORS["overlap"]),
        ("harness_only_share", "harness-only", PROVIDER_COLORS["harness_only"]),
        ("unaccounted_share", "unaccounted", PROVIDER_COLORS["unaccounted"]),
    ]
    rows: list[tuple[str, dict[str, Any]]] = [(f"{_provider_label(report.get('provider', '-'))}", timing)]
    if baseline is not None:
        rows.append((_provider_label(baseline.get("provider", "-")), _metrics(baseline).get("timings") or {}))
    y_positions = list(range(len(rows)))
    left = [0.0] * len(rows)
    for field, label, color in split_fields:
        values = [
            float((row_timing.get(field) if row_timing else 0.0) or 0.0) * 100.0
            for _, row_timing in rows
        ]
        ax.barh(
            y_positions,
            values,
            left=left,
            height=0.5,
            color=color,
            label=label,
            edgecolor="white",
            linewidth=0.6,
        )
        for index, value in enumerate(values):
            if value >= 5.0:
                ax.text(
                    left[index] + value / 2.0,
                    index,
                    f"{value:.1f}%",
                    ha="center",
                    va="center",
                    color="white",
                    fontsize=8.5,
                )
        left = [a + b for a, b in zip(left, values, strict=True)]
    ax.set_yticks(y_positions, [row[0] for row in rows])
    ax.set_xlim(0, 100)
    ax.set_xlabel("share of engine wall time (%)")
    ax.set_title("Wall-clock split (diagnostic timing model)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.24), ncol=2, frameon=False)

    ax = axes[1, 0]
    states = metrics.get("init_states") or []
    by_case = {(item.get("task_id"), item.get("init_state")): bool(item.get("success")) for item in report.get("results") or []}
    cell_colors = [
        [((0.75, 0.90, 0.72, 1.0) if by_case.get((task.get("task_id"), state)) else (0.96, 0.73, 0.70, 1.0)) if (task.get("task_id"), state) in by_case else (0.88, 0.88, 0.88, 1.0) for state in states]
        for task in tasks
    ]
    ax.imshow(cell_colors, aspect="auto")
    for row_index, task in enumerate(tasks):
        for column_index, state in enumerate(states):
            outcome = by_case.get((task.get("task_id"), state))
            if outcome is None:
                text = "–"
            else:
                text = "✓" if outcome else "✗"
            ax.text(column_index, row_index, text, ha="center", va="center", fontsize=12, color="#1b1b1b")
    ax.set_xticks(range(len(states)), [f"state {state}" for state in states])
    ax.set_yticks(
        range(len(tasks)),
        [f"T{task.get('task_id')} {name}" for task, name in zip(tasks, instructions, strict=True)],
    )
    ax.set_title("Case outcomes by task × fixed initial state")
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks([index - 0.5 for index in range(1, len(states))], minor=True)
    ax.set_yticks([index - 0.5 for index in range(1, len(tasks))], minor=True)
    ax.grid(which="minor", color="white", linewidth=1.2)
    ax.tick_params(which="minor", length=0)

    ax = axes[1, 1]
    for result in report.get("results") or []:
        success = bool(result.get("success"))
        ax.scatter(
            float(result.get("elapsed_s") or 0.0),
            _case_total_tokens(result) / 1000.0,
            s=46,
            color=SUCCESS_COLOR if success else FAILURE_COLOR,
            alpha=0.85,
            edgecolor="white",
            linewidth=0.5,
            zorder=3,
        )
        if not success:
            ax.annotate(
                f"T{result.get('task_id')}/S{result.get('init_state')}",
                (float(result.get("elapsed_s") or 0.0), _case_total_tokens(result) / 1000.0),
                xytext=(5, 5),
                textcoords="offset points",
                color=FAILURE_COLOR,
                fontsize=8,
            )
    ax.set_title("DeepSeek case cost and engine time")
    ax.set_xlabel("engine time (s)")
    ax.set_ylabel("tokens (thousands)")
    ax.grid(alpha=0.2, linewidth=0.5, zorder=0)

    fig.savefig(output, dpi=180, facecolor="white")
    plt.close(fig)


def _font(size: int, bold: bool = False):
    import matplotlib
    from PIL import ImageFont

    filename = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    path = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / filename
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _fit_text(draw: Any, text: str, font: Any, max_width: int) -> str:
    if draw.textlength(text, font=font) <= max_width:
        return text
    shortened = text
    while len(shortened) > 4 and draw.textlength(shortened + "…", font=font) > max_width:
        shortened = shortened[:-1]
    return shortened + "…" if shortened != text else text


class StepFrameRecorder:
    """Capture LIBERO camera frames after each environment step.

    ``LiberoAdapter._render_png`` intentionally refuses to render outside the
    environment-owning thread because its existing OSMesa context is
    thread-local. This recorder instead creates a separate ``mujoco.Renderer``
    per calling thread. In Live mode the actuator worker can therefore capture
    the intermediate simulation steps for a continuous demo without changing
    the agent's observation frames. Unlike ``env.sim.render``, the standalone
    renderer returns an upright buffer in the tested OSMesa stack, so the
    captured image is used as-is.
    """

    def __init__(
        self,
        env: Any,
        *,
        width: int = 256,
        height: int = 256,
        camera_name: str = "agentview",
        max_frames: int = 4096,
    ) -> None:
        self.env = env
        self.width = int(width)
        self.height = int(height)
        self.camera_name = camera_name
        self.max_frames = int(max_frames)
        self.frames: list[Any] = []
        self.error: str | None = None
        self._renderers = threading.local()
        self._lock = threading.Lock()
        self._model = getattr(env.sim.model, "_model", env.sim.model)
        self._data = getattr(env.sim.data, "_data", env.sim.data)

    def _renderer(self) -> Any:
        import mujoco

        renderer = getattr(self._renderers, "renderer", None)
        if renderer is None:
            renderer = mujoco.Renderer(self._model, height=self.height, width=self.width)
            self._renderers.renderer = renderer
        return renderer

    def capture(self) -> bool:
        """Render and store the current scene, returning whether it worked."""
        with self._lock:
            if self.error is not None or len(self.frames) >= self.max_frames:
                return False
            try:
                import numpy as np

                renderer = self._renderer()
                renderer.update_scene(self._data, camera=self.camera_name)
                # The standalone mujoco.Renderer returns an upright buffer in the
                # tested OSMesa stack. Do not reuse LiberoAdapter's vertical flip,
                # which is specific to env.sim.render.
                image = np.asarray(renderer.render())[:, :, :3].astype(np.uint8)
                self.frames.append(image.copy())
                return True
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                return False


def _frame_plan(run_dir: Path, max_frames: int = 24) -> list[dict[str, str]]:
    """Return unique frames in order with captions from events."""
    events_path = run_dir / "events.jsonl"
    if not events_path.is_file():
        raise SystemExit(f"run log not found for demo frames: {run_dir / 'events.jsonl'}")
    frames_dir = run_dir / "frames"
    events = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    last_action = "initial state"
    plan: list[dict[str, str]] = []
    seen_hashes: set[str] = set()
    for event in events:
        kind = event.get("event")
        if kind == "action":
            command = str(event.get("command") or "")
            last_action = command + ("" if event.get("ok") is not False else " (failed)")
        elif kind == "observation":
            caption = last_action
            if "task_success=true" in str(event.get("summary") or ""):
                caption += " — task_success=true"
            for frame_name in event.get("frames") or []:
                frame_path = frames_dir / str(frame_name)
                if not frame_path.is_file():
                    continue
                digest = hashlib.sha256(frame_path.read_bytes()).hexdigest()
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                plan.append({"name": str(frame_name), "caption": caption, "path": str(frame_path)})
                if len(plan) >= max_frames:
                    return plan
    return plan


def _make_gif(
    frames: list[dict[str, str]],
    title: str,
    subtitle: str,
    output: Path,
) -> None:
    from PIL import Image, ImageDraw

    title_font = _font(16, bold=True)
    subtitle_font = _font(12)
    caption_font = _font(16)
    title_height = 56
    caption_height = 38
    size = 512
    gif_frames = []
    durations = []
    for index, frame in enumerate(frames):
        image = Image.open(frame["path"]).convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (size, size + title_height + caption_height), "white")
        canvas.paste(image, (0, title_height))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((0, 0, size, title_height), fill=(27, 37, 53))
        title_text = _fit_text(draw, title, title_font, size - 24)
        subtitle_text = _fit_text(draw, subtitle, subtitle_font, size - 24)
        draw.text((12, 8), title_text, fill="white", font=title_font)
        draw.text((12, 31), subtitle_text, fill=(213, 223, 237), font=subtitle_font)
        draw.rectangle((0, size + title_height, size, size + title_height + caption_height), fill=(247, 247, 247))
        caption = _fit_text(draw, frame["caption"], caption_font, size - 24)
        draw.text((12, size + title_height + 9), caption, fill=(20, 20, 20), font=caption_font)
        gif_frames.append(canvas)
        durations.append(1800 if index == len(frames) - 1 else 1000)
    gif_frames[0].save(
        output,
        save_all=True,
        append_images=gif_frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )


def _continuous_canvas(
    frame: Any,
    *,
    title: str,
    subtitle: str,
    title_font: Any,
    subtitle_font: Any,
    width: int,
    title_height: int = 56,
) -> Any:
    from PIL import Image, ImageDraw

    image = Image.fromarray(frame).convert("RGB").resize((width, width), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (width, width + title_height), "white")
    canvas.paste(image, (0, title_height))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, width, title_height), fill=(27, 37, 53))
    draw.text((12, 8), _fit_text(draw, title, title_font, width - 24), fill="white", font=title_font)
    draw.text(
        (12, 31),
        _fit_text(draw, subtitle, subtitle_font, width - 24),
        fill=(213, 223, 237),
        font=subtitle_font,
    )
    return canvas


def _make_continuous_gif(
    frames: list[Any],
    title: str,
    subtitle: str,
    output: Path,
    *,
    fps: float = 12.0,
    width: int = 384,
    stride: int = 2,
    colors: int | None = None,
) -> None:
    """Encode step-captured frames as a continuous animated GIF.

    ``colors`` enables per-frame palette quantization for a smaller README
    asset. The MP4 encoder keeps full color; use it when inspecting visual
    details.
    """
    from PIL import Image

    selected = frames[:: max(1, int(stride))]
    if not selected:
        raise ValueError("no captured frames")
    title_font = _font(16, bold=True)
    subtitle_font = _font(12)
    gif_frames = []
    for frame in selected:
        canvas = _continuous_canvas(
            frame,
            title=title,
            subtitle=subtitle,
            title_font=title_font,
            subtitle_font=subtitle_font,
            width=width,
        )
        if colors is not None:
            canvas = canvas.quantize(
                colors=max(2, min(256, int(colors))),
                method=Image.Quantize.MEDIANCUT,
                dither=Image.Dither.FLOYDSTEINBERG,
            )
        gif_frames.append(canvas)
    duration_ms = max(1, round(1000.0 / fps))
    durations = [duration_ms] * len(gif_frames)
    durations[-1] = max(duration_ms, 1500)
    gif_frames[0].save(
        output,
        save_all=True,
        append_images=gif_frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )


def _make_continuous_mp4(
    frames: list[Any],
    title: str,
    subtitle: str,
    output: Path,
    *,
    fps: float = 20.0,
    width: int = 512,
    stride: int = 1,
) -> None:
    """Encode step-captured frames as an MP4 (requires OpenCV)."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise RuntimeError("MP4 output requires OpenCV (cv2)") from exc
    selected = frames[:: max(1, int(stride))]
    if not selected:
        raise ValueError("no captured frames")
    title_font = _font(16, bold=True)
    subtitle_font = _font(12)
    writer = cv2.VideoWriter(
        str(output),
        cv2.VideoWriter_fourcc(*"mp4v"),
        float(fps),
        (int(width), int(width) + 56),
    )
    if not writer.isOpened():
        raise RuntimeError("OpenCV could not open an MP4 writer")
    try:
        for frame in selected:
            canvas = _continuous_canvas(
                frame,
                title=title,
                subtitle=subtitle,
                title_font=title_font,
                subtitle_font=subtitle_font,
                width=int(width),
            )
            writer.write(cv2.cvtColor(np.asarray(canvas), cv2.COLOR_RGB2BGR))
    finally:
        writer.release()


def _pick_storyboard_frames(frames: list[dict[str, str]], count: int = 6) -> list[dict[str, str]]:
    if len(frames) <= count:
        return frames
    indices = sorted({round(index * (len(frames) - 1) / (count - 1)) for index in range(count)})
    return [frames[index] for index in indices]


def _make_storyboard(
    frames: list[dict[str, str]],
    title: str,
    subtitle: str,
    trace: str,
    output: Path,
) -> None:
    from PIL import Image, ImageDraw

    chosen = _pick_storyboard_frames(frames)
    columns = 3
    rows = max(1, math.ceil(len(chosen) / columns))
    image_size = 256
    caption_height = 34
    gap = 12
    margin = 16
    header_height = 62
    footer_height = 44
    width = margin * 2 + columns * image_size + (columns - 1) * gap
    height = header_height + rows * (image_size + caption_height) + (rows - 1) * gap + footer_height
    canvas = Image.new("RGB", (width, height), (250, 250, 250))
    draw = ImageDraw.Draw(canvas)
    title_font = _font(17, bold=True)
    subtitle_font = _font(12)
    caption_font = _font(12)
    footer_font = _font(12)
    draw.text((margin, 8), _fit_text(draw, title, title_font, width - margin * 2), fill=(20, 20, 20), font=title_font)
    draw.text(
        (margin, 33),
        _fit_text(draw, subtitle, subtitle_font, width - margin * 2),
        fill=(80, 80, 80),
        font=subtitle_font,
    )
    for index, frame in enumerate(chosen):
        row, column = divmod(index, columns)
        x = margin + column * (image_size + gap)
        y = header_height + row * (image_size + caption_height + gap)
        image = Image.open(frame["path"]).convert("RGB").resize((image_size, image_size), Image.Resampling.LANCZOS)
        canvas.paste(image, (x, y))
        caption = _fit_text(draw, frame["caption"], caption_font, image_size - 8)
        draw.text((x + 2, y + image_size + 8), caption, fill=(35, 35, 35), font=caption_font)
    footer = _fit_text(draw, trace, footer_font, width - margin * 2)
    draw.text((margin, height - footer_height + 13), footer, fill=(70, 70, 70), font=footer_font)
    canvas.save(output)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", required=True, help="DeepSeek/agent report JSON")
    parser.add_argument("--baseline-report", default=None, help="optional scripted-control report JSON for the wall split")
    parser.add_argument("--task-id", type=int, default=0, help="task id to show in the demo")
    parser.add_argument("--init-state", type=int, default=0, help="initial state index to show in the demo")
    parser.add_argument("--output-dir", default=None, help="directory for generated assets (default: report directory)")
    args = parser.parse_args(argv)

    report_path = Path(args.report).expanduser()
    report = _load(report_path)
    baseline = _load(Path(args.baseline_report).expanduser()) if args.baseline_report else None
    output_dir = Path(args.output_dir).expanduser() if args.output_dir else report_path.parent
    output_dir.mkdir(parents=True, exist_ok=True)

    _build_overview(report, baseline, output_dir / "evaluation-overview.png")

    selected = next(
        (
            item
            for item in report.get("results") or []
            if item.get("task_id") == args.task_id and item.get("init_state") == args.init_state
        ),
        None,
    )
    if selected is None:
        raise SystemExit(f"case task {args.task_id} / state {args.init_state} not found in {report_path}")
    run_dir = _resolve_run_dir(selected.get("run_dir"))
    if run_dir is None:
        raise SystemExit(
            "demo run logs were not found; run the evaluation in this checkout or pass an existing report"
        )
    frames = _frame_plan(run_dir)
    if not frames:
        raise SystemExit(f"no frames were found for the selected case in {run_dir}")

    language = str(selected.get("language") or selected.get("task_name") or "")
    title = f"OpenSkyRUA × LIBERO · {_provider_label(str(report.get('provider', '-')))}"
    subtitle = f"task {args.task_id} / init state {args.init_state} — {language}"
    _make_gif(frames, title, subtitle, output_dir / "demo.gif")
    trace_commands = [
        str(trace.get("command") or "")
        for trace in selected.get("trace") or []
        if str(trace.get("status") or "") in {"OK", "DONE"} and str(trace.get("command") or "") != "done"
    ]
    trace = "Commands: " + (" → ".join(trace_commands) if trace_commands else "none")
    _make_storyboard(frames, title, subtitle, trace, output_dir / "demo-storyboard.png")

    print(f"charts: {output_dir / 'evaluation-overview.png'}", flush=True)
    print(f"demo: {output_dir / 'demo.gif'}", flush=True)
    print(f"storyboard: {output_dir / 'demo-storyboard.png'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
