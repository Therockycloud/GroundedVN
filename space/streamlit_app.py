"""Streamlit demo for GroundedVN."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine import ask, build  # noqa: E402

EXAMPLES = [
    "Nhân viên mới phải hoàn tất khóa an toàn trong bao lâu?",
    "What is the yellow key serial prefix?",
    "Máy tính xách tay được cấp ở đâu?",
    "Giá cổ phiếu Harbor Robotics hôm nay là bao nhiêu?",
]

st.set_page_config(page_title="GroundedVN", page_icon="📄")


@st.cache_resource(show_spinner="Đang nạp mô hình và lập chỉ mục tài liệu…")
def pipeline():  # type: ignore[no-untyped-def]
    return build()


st.title("GroundedVN")
st.markdown(
    "Hỏi đáp tiếng Việt/Anh trên 40 tài liệu nội bộ giả lập của công ty *Harbor Robotics*. "
    "Câu trả lời trích nguyên văn từ tài liệu kèm nguồn; không đủ căn cứ thì từ chối.  \n"
    "BM25 + vector (RRF) + cross-encoder reranker, không dùng LLM · "
    "[Mã nguồn](https://github.com/Therockycloud/GroundedVN)"
)

service, titles = pipeline()
example = st.selectbox("Câu hỏi mẫu", [""] + EXAMPLES)
question = st.text_input("Câu hỏi", value=example)
if question.strip():
    resp = ask(service, question.strip())
    if resp.status == "abstained":
        st.warning("Không trả lời: tài liệu không có đủ thông tin cho câu hỏi này.")
    else:
        st.success(resp.answer or "")
        sources = sorted(
            {titles.get(c.title or "", c.title or c.source_ref) for c in resp.citations}
        )
        st.caption("Nguồn: " + "; ".join(sources))
