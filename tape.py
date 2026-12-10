"""Hugging Face Space 入口。

页面和接口仍由原来的 FastAPI 提供。Gradio 只负责在 Space 里把进程拉起来。
"""

from __future__ import annotations

import os

import gradio as gr
import spaces
from gradio.routes import App

from app.main import app as site

_create_app = App.create_app


def _create_app_with_site(blocks, *args, **kwargs):
    host = _create_app(blocks, *args, **kwargs)
    host.router.routes[:0] = list(site.router.routes)
    return host


App.create_app = _create_app_with_site


@spaces.GPU(duration=15)
def _zero_gpu_marker():
    """ZeroGPU 启动时要看到一个已注册的 GPU 函数。行情计算不走这里。"""
    return "ok"


with gr.Blocks(title="纸带 · 模拟行情终端") as demo:
    gr.Markdown("行情页在站点根路径。")
    marker = gr.Textbox(visible=False)
    gr.Button(visible=False).click(_zero_gpu_marker, outputs=marker)


if __name__ == "__main__":
    demo.launch(
        server_name="0.0.0.0",
        server_port=int(os.environ.get("PORT", "7860")),
        ssr_mode=False,
        show_error=True,
    )
