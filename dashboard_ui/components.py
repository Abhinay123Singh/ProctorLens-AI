from base64 import b64encode
from html import escape
import streamlit as st

PATHS = {
    "users":"M3 21v-2a6 6 0 0112 0v2M9 11a4 4 0 100-8 4 4 0 000 8m7-8q6 4 0 8m2 3q4 1 4 7",
    "sessions":"M3 5h18v14H3ZM7 3v4m10-4v4M3 10h18m-14 4h4",
    "clock":"M12 2a10 10 0 100 20 10 10 0 000-20m0 5v6l4 2",
    "pulse":"M2 12h5l3-8 4 16 3-8h5",
    "review":"M5 3h14v18H5ZM8 12l3 3 5-6",
    "eye":"M2 12Q12-3 22 12 12 27 2 12Zm10-3a3 3 0 100 6 3 3 0 000-6",
    "shield":"M12 2l8 3v7q0 6-8 10-8-4-8-10V5Zm-4 10 3 3 5-6",
    "chart":"M3 3v18h18M8 16v-5m5 5V5m5 11V9",
    "image":"M3 4h18v16H3ZM3 18l6-7 5 5 3-3 4 4M15 8h1"}


def cards(items, features=False):
    text = '<div class="grid' + (' three' if features else '') + '">'
    for i,(icon,title,value) in enumerate(items):
        color = "#265AC5" if i % 2 else "#09786E"
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" stroke="{color}" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8" fill="none"><path d="{PATHS[icon]}"/></svg>'
        data = b64encode(svg.encode()).decode()
        text += f'<div class="card"><span class="symbol"><img width="22" height="22" src="data:image/svg+xml;base64,{data}" alt=""></span>'
        if features:
            text += f'<b>{escape(title)}</b><div class="muted">{escape(value)}</div>'
        else:
            text += f'<div class="num">{escape(str(value if value is not None else "â€”"))}</div><div class="muted">{escape(title)}</div>'
        text += "</div>"
    st.html(text+"</div>")


def go(page, sid=None):
    st.session_state.page = page
    if sid is not None:
        st.session_state.selected = sid


def button(text, page, key, sid=None, primary=False, icon="arrow_forward"):
    st.button(text, key=key, type="primary" if primary else "secondary",
              icon=f":material/{icon}:",on_click=go,args=(page,sid),width="stretch")


def clock(seconds):
    if seconds is None:
        return "â€”"
    m,s = divmod(round(seconds),60)
    return f"{m//60}h {m%60:02}m" if m>=60 else f"{m}m {s:02}s"


