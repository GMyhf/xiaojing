# -*- coding: utf-8 -*-
"""小鲸的眼睛：给一张照片，用两三句中文说看到了什么。

可选功能（config.json 里 "vision_eye": true 才启用）：CPU 跑 Qwen3-VL-2B，不占聊天模型的显存。
用法：python vision_eye.py <图片路径>
"""
import argparse
import os
import sys

import torch
from PIL import Image
from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except Exception:
    pass

MODEL = os.environ.get("XIAOJING_VISION_MODEL") or "Qwen/Qwen3-VL-2B-Instruct"
MAX_SIDE = 768
DEFAULT_ASK = ("用两三句简短的中文说说这张照片里有什么。有人就说在做什么；有吃的就说什么吃的；"
               "图里有字就照抄一小段。看不到的不要编。")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--ask", default=DEFAULT_ASK)
    ap.add_argument("--max-new-tokens", type=int, default=90)
    a = ap.parse_args()

    proc = AutoProcessor.from_pretrained(MODEL)
    model = Qwen3VLForConditionalGeneration.from_pretrained(
        MODEL, dtype=torch.bfloat16, device_map="cpu")
    model.eval()

    img = Image.open(a.image).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    messages = [{"role": "user", "content": [
        {"type": "image", "image": img},
        {"type": "text", "text": a.ask},
    ]}]
    inputs = proc.apply_chat_template(
        messages, add_generation_prompt=True, tokenize=True,
        return_dict=True, return_tensors="pt")
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=a.max_new_tokens, do_sample=False)
    text = proc.decode(out[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True).strip()
    if not text:
        return 1
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
