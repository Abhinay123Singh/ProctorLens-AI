from pathlib import Path
from html import escape
import base64
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]


def asset(name):
    return "data:image/svg+xml;base64," + base64.b64encode((ROOT/"assets"/name).read_bytes()).decode()


def brand():
    st.html(f'<div class="brand"><img width="40" height="40" alt="" src="{asset("logo.svg")}">ProctorLens <span>AI</span></div>')


def intro(tag,title,description):
    st.html(f'<div class="eyebrow">{escape(tag)}</div><h1>{escape(title)}</h1><div class="muted">{escape(description)}</div>')


def style():
    st.html("""<style>
    .stApp{
        --pl-card:light-dark(#FFFFFF,#122035);
        --pl-ink:light-dark(#112646,#EAF1FF);
        --pl-dim:light-dark(#52667E,#B1C3DB);
        --pl-edge:light-dark(#DFE7F0,#283953);
        --pl-teal:light-dark(#05746E,#55DEC9);
        --pl-tint:light-dark(#E1F5F1,#163A40);
    }
    [data-testid=stMainBlockContainer]{max-width:1440px;padding:4rem 4.5% 3rem}
    [data-testid=stSidebar]{min-width:248px}
    [data-testid=stSidebar] [data-testid=stSidebarUserContent]{padding:1.2rem}
    [data-testid=stSidebar] .stButton button{justify-content:flex-start;padding:.6rem .85rem}
    [data-testid=stSidebar] .stButton button>div{justify-content:flex-start}
    [data-testid=stText]{white-space:pre-wrap;overflow-wrap:anywhere}
    [data-testid=stSidebar] .brand{margin-bottom:22px}
    [data-testid=stSidebar] [data-testid=stVerticalBlock]{gap:.32rem}
    [data-testid=stSidebar] .eyebrow{margin:18px 0 7px 10px}
    [data-testid=stSidebar] .st-key-project_links,[data-testid=stSidebar] .st-key-demo_controls{
        border-bottom:1px solid var(--pl-edge);padding-bottom:.8rem;margin-bottom:.7rem
    }
    [data-testid=stSidebar] .st-key-project_links a{font-size:.9rem;white-space:normal}
    [data-testid=stSidebar] .st-key-demo_controls .eyebrow{margin:8px 0 0}
    .brand{display:flex;align-items:center;font-size:21px;font-weight:750;letter-spacing:-.75px;color:var(--pl-ink);white-space:nowrap}
    .brand img{margin-right:10px}.brand span{margin-left:5px;color:var(--pl-teal)}
    .eyebrow{font:700 11px/1.6 'Segoe UI',sans-serif;letter-spacing:1.6px;text-transform:uppercase;color:var(--pl-teal)}
    .muted{font-size:15px;line-height:1.65;color:var(--pl-dim)}
    .stApp h1,.stApp h2,.stApp h3{color:var(--pl-ink);letter-spacing:-.035em;line-height:1.2}
    .stApp h1{font-size:30px;padding:.28rem 0;margin:0}.stApp h2{font-size:23px}.stApp h3{font-size:18px}
    .stApp .hero{font-size:clamp(35px,4.2vw,62px);line-height:1.06;letter-spacing:-.052em;margin:18px 0 20px}
    .hero span{color:var(--pl-teal)}.lead{max-width:505px;font-size:18px;line-height:1.65;color:var(--pl-dim)}
    .stButton button,.stDownloadButton button,.stFormSubmitButton button{min-height:43px;font-weight:600;transition:.18s}
    .stButton button:hover,.stDownloadButton button:hover{transform:translateY(-1px)}
    [data-testid=stMain] button[kind=primary]{color:white;background:#067B73;border-color:#067B73}
    .card,[data-testid=stMain] [data-testid=stVerticalBlock][style*="border: 1px"]{border:1px solid var(--pl-edge);border-radius:17px;background:var(--pl-card);box-shadow:0 5px 18px #0D253707}
    .card{padding:20px;transition:.2s;height:100%;overflow-wrap:anywhere}
    .card:hover{border-color:#56BCAF;box-shadow:0 8px 22px #17314C0D;transform:translateY(-2px)}
    .grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:16px;margin:6px 0}
    .three{grid-template-columns:repeat(3,minmax(0,1fr))}
    .num{font-weight:700;font-size:28px;letter-spacing:-1px;margin:8px 0}
    .card b{font-size:17px;display:block;margin:14px 0 7px}
    .symbol{display:inline-flex;align-items:center;justify-content:center;width:38px;height:38px;border-radius:12px;background:var(--pl-tint);color:var(--pl-teal)}
    .grid:not(.three) .symbol{float:right}
    .grid:not(.three) .muted{font-size:14px;clear:both}
    .grid:not(.three) .card{padding:18px}
    .grid:not(.three) .num{margin:0 0 7px}
    .st-key-nav button[kind=secondary],.st-key-hero button[kind=secondary]{color:var(--pl-ink);background:var(--pl-card);border-color:var(--pl-edge)}
    .st-key-chart0,.st-key-chart1,.st-key-chart2,.st-key-chart3,.st-key-chart4,.st-key-chart5{background:var(--pl-card);box-shadow:0 5px 18px #0D253707;border:1px solid var(--pl-edge);border-radius:16px;padding:18px}
    .grid .card:nth-child(even) .symbol{background:#E4EEFF;color:#265AC5}
    .rail{background:#152D4B;color:#CEE0F6;border-radius:14px;font-size:13px;line-height:1.7;padding:16px;margin-top:1rem}
    .rail strong{color:#69E4D0}.split{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
    .st-key-nav{border-bottom:1px solid var(--pl-edge);padding-bottom:16px}
    .st-key-hero{padding:2.25rem 0 1rem}
    .st-key-nav button[kind=secondary]{background:transparent;border:none}
    .st-key-notice{background:#10284B;padding:26px;border-radius:18px}
    .st-key-notice *{color:#F2F8FF!important}
    @media(max-width:1100px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.three{grid-template-columns:1fr}}
    @media(max-width:640px){.card{padding:14px}.grid:not(.three) .symbol{display:none}.num{font-size:23px}.st-key-hero{padding:.5rem 0}.lead{font-size:16px}}
    </style>""")
