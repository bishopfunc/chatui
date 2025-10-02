import base64
import json
from typing import Any, Dict, List

import streamlit as st
from openai import AzureOpenAI

from utils import convert_to_base64, convert_to_html  # あなたの既存ユーティリティ

st.set_page_config(layout="wide", page_title="Azure OpenAI Vision Chat")
st.title("Chat with images (Azure OpenAI)")
st.caption("マルチモーダル履歴を維持・送信。キーは保存しません。")


# ========== セッション初期化 ==========
def init_state():
    st.session_state.setdefault("history", [])  # チャット履歴
    st.session_state.setdefault("pending_images", [])  # 添付したが未送信の画像
    st.session_state.setdefault(
        "azure_endpoint", st.secrets.get("AZURE_OPENAI_ENDPOINT", "")
    )
    st.session_state.setdefault(
        "azure_api_key", st.secrets.get("AZURE_OPENAI_API_KEY", "")
    )
    st.session_state.setdefault(
        "azure_api_version",
        st.secrets.get("AZURE_OPENAI_API_VERSION", "2024-08-01-preview"),
    )
    st.session_state.setdefault(
        "deployment_name", st.secrets.get("AZURE_OPENAI_DEPLOYMENT_NAME", "")
    )
    st.session_state.setdefault(
        "system_prompt", "You are a helpful, concise multimodal assistant."
    )


init_state()


# ========== Azure OpenAI client ==========
def get_azure_client(endpoint: str, api_key: str, api_version: str) -> AzureOpenAI:
    return AzureOpenAI(
        api_key=api_key,
        azure_endpoint=endpoint,
        api_version=api_version,
    )


# ========== サイドバー設定 ==========
with st.sidebar:
    st.subheader("🔧 Azure OpenAI settings")
    st.session_state["azure_endpoint"] = st.text_input(
        "Endpoint",
        st.session_state["azure_endpoint"],
        help="https://<resource>.openai.azure.com",
    )
    st.session_state["azure_api_key"] = st.text_input(
        "API Key", st.session_state["azure_api_key"], type="password"
    )
    st.session_state["azure_api_version"] = st.text_input(
        "API Version",
        st.session_state["azure_api_version"],
        help="例: 2024-08-01-preview",
    )
    st.session_state["deployment_name"] = st.text_input(
        "Deployment name (Vision対応)",
        st.session_state["deployment_name"],
        help="Azureポータルの Deployments で作成した名前（モデル名ではありません）",
    )

    st.markdown("---")
    st.subheader("⚙️ オプション")
    st.session_state["system_prompt"] = st.text_area(
        "System prompt", st.session_state["system_prompt"], height=100
    )

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("🧹 Clear chat", use_container_width=True):
            st.session_state["history"].clear()
            st.session_state["pending_images"] = []
            st.success("履歴をクリアしました。")
    with col_b:
        hist_json = json.dumps(
            st.session_state["history"], ensure_ascii=False, indent=2
        )
        st.download_button(
            "⬇️ Export history (JSON)",
            data=hist_json.encode("utf-8"),
            file_name="chat_history.json",
            mime="application/json",
            use_container_width=True,
        )


# ========== ヘルパー ==========
def upload_images() -> List[str]:
    files = st.file_uploader(
        "Upload image(s) to chat about (max 7)",
        type=["png", "jpg", "jpeg"],
        accept_multiple_files=True,
        key="uploader",
    )
    if not files:
        return []

    if len(files) > 7:
        st.error("Please upload at most 7 images.")
        st.stop()

    images_b64 = []
    cols = st.columns(len(files))
    for i, f in enumerate(files):
        b64 = convert_to_base64(f)
        images_b64.append(b64)
        with cols[i]:
            st.markdown(f"**Image {i + 1}**")
            st.markdown(convert_to_html(b64), unsafe_allow_html=True)
    return images_b64


def render_history():
    for turn in st.session_state["history"]:
        role = "assistant" if turn["role"] == "assistant" else "user"
        with st.chat_message(role):
            for part in turn["content"]:
                if part.get("type") == "text":
                    st.markdown(part.get("text", ""))
                elif part.get("type") == "image_url":
                    url = part.get("image_url", {}).get("url", "")
                    if url.startswith("data:image"):
                        try:
                            _, b64 = url.split(",", 1)
                            img_bytes = base64.b64decode(b64)
                            st.image(
                                img_bytes,
                                caption="(history image)",
                                use_container_width=False,
                            )
                        except Exception:
                            st.caption("⚠️ 画像の復元に失敗しました。")
                    else:
                        st.image(
                            url, caption="(history image)", use_container_width=False
                        )


def build_user_content(question: str, images_b64: List[str]) -> List[Dict[str, Any]]:
    parts: List[Dict[str, Any]] = []
    if question.strip():
        parts.append({"type": "text", "text": question.strip()})
    for b64 in images_b64:
        parts.append(
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
        )
    return parts


def call_azure_with_history(
    client: AzureOpenAI,
    deployment_name: str,
    system_prompt: str,
    history: List[Dict[str, Any]],
) -> str:
    messages: List[Dict[str, Any]] = []
    if system_prompt:
        messages.append(
            {"role": "system", "content": [{"type": "text", "text": system_prompt}]}
        )
    messages.extend(history)

    resp = client.chat.completions.create(
        model=deployment_name,
        messages=messages,
        temperature=0.2,
    )
    return resp.choices[0].message.content


# ========== レイアウト ==========
left, right = st.columns([2, 1], vertical_alignment="top")
with right:
    st.subheader("🖼️ Images")
    current_images_b64 = upload_images()
    if current_images_b64:
        st.session_state["pending_images"] = current_images_b64
    if st.session_state["pending_images"]:
        st.caption(
            f"Pending images: {len(st.session_state['pending_images'])} file(s) ready to send."
        )

with left:
    st.subheader("💬 Chat")
    render_history()
    c_send1, c_send2 = st.columns([5, 1])
    with c_send1:
        user_msg = st.chat_input("質問やコメントを入力（画像は右で添付）")
    # with c_send2:
    #     send_clicked = st.button("Send", use_container_width=True)


# ========== 送信処理 ==========
# should_send = (user_msg is not None) or send_clicked
should_send = user_msg is not None

if should_send:
    question_text = (user_msg or "").strip()
    images_b64_for_send = list(st.session_state.get("pending_images", []))

    if not question_text and not images_b64_for_send:
        st.warning("送信するテキストまたは画像がありません。")
        st.stop()

    if not (
        st.session_state["azure_endpoint"]
        and st.session_state["azure_api_key"]
        and st.session_state["deployment_name"]
    ):
        st.error("Azure設定が不足しています（Endpoint / API Key / Deployment name）。")
        st.stop()

    user_content = build_user_content(question_text, images_b64_for_send)
    st.session_state["history"].append({"role": "user", "content": user_content})

    with st.chat_message("user"):
        for p in user_content:
            if p["type"] == "text":
                st.markdown(p["text"])
            elif p["type"] == "image_url":
                st.image(p["image_url"]["url"])

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                client = get_azure_client(
                    endpoint=st.session_state["azure_endpoint"],
                    api_key=st.session_state["azure_api_key"],
                    api_version=st.session_state["azure_api_version"],
                )
                answer = call_azure_with_history(
                    client=client,
                    deployment_name=st.session_state["deployment_name"],
                    system_prompt=st.session_state["system_prompt"],
                    history=st.session_state["history"],
                )
            except Exception as e:
                st.error(f"Azure OpenAI call failed: {e}")
                st.stop()
            st.markdown(answer)

    st.session_state["history"].append(
        {"role": "assistant", "content": [{"type": "text", "text": answer}]}
    )
    st.session_state["pending_images"] = []  # 送信後はクリア
