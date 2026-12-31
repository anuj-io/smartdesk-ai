"""Streamlit entry point for SmartDesk."""

from dotenv import load_dotenv


def main() -> None:
    import streamlit as st

    from smartdesk.ui import render_app

    load_dotenv()
    st.set_page_config(page_title="SmartDesk AI", page_icon="💬", layout="centered")
    render_app()


if __name__ == "__main__":
    main()
