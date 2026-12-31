"""Streamlit entry point for SmartDesk."""

from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

from smartdesk.supervisor import build_supervisor


def main() -> None:
    load_dotenv()
    st.set_page_config(page_title="SmartDesk AI", page_icon="💬")
    st.title("SmartDesk AI")
    st.caption("IT and HR helpdesk")

    if "thread_id" not in st.session_state:
        st.session_state.thread_id = str(uuid4())
    if "messages" not in st.session_state:
        st.session_state.messages = []

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])

    if prompt := st.chat_input("Ask an IT or HR question"):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.write(prompt)
        result = build_supervisor().invoke(
            {"thread_id": st.session_state.thread_id, "messages": st.session_state.messages}
        )
        notice = result["notice"]
        st.session_state.messages.append({"role": "assistant", "content": notice})
        with st.chat_message("assistant"):
            st.write(notice)


if __name__ == "__main__":
    main()
