"""Tieout intake - Streamlit version of the intake website.

Run from the AI Project folder:
    .venv\\Scripts\\python.exe -m streamlit run app\\intake.py

This is only a second front end. All the work (read, hide sensitive numbers, sort, check,
save) is done by tools/intake/, the same code the Flask site (start_intake_site.bat) uses,
and both write to the same place: intake/intake.db (gitignored). Use whichever site you
like; if Streamlit won't install on your laptop, use the Flask one.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from intake import ai_assist, checklist, pipeline, store   # noqa: E402
from intake.classify import DOC_TYPES                      # noqa: E402

st.set_page_config(page_title="Tieout intake", page_icon="📂", layout="wide")


@st.cache_resource
def db(path: str):
    return store.connect(path)


conn = db(os.environ.get("INTAKE_DB") or str(store.DEFAULT_DB))

st.title("Document intake")
st.caption("The owner's files go in. We hide SSNs, EINs, card, routing and account numbers "
           "before anything is saved, sort each file, and show what's still missing. "
           "Original files are never kept.")

# ---- who and which business --------------------------------------------------------------
with st.sidebar:
    who = st.text_input("Your name", key="who").strip()[:60]
    clients = store.clients(conn)
    options = {f"{c['name']} ({c['n_docs']} files)": c["id"] for c in clients}
    pick = st.selectbox("Business", ["-- start a new one --"] + list(options))
    if pick == "-- start a new one --":
        new_name = st.text_input("New business name",
                                 help="Put SYNTHETIC in the name for practice companies.")
        if st.button("Start", disabled=not (who and new_name.strip())):
            store.add_client(conn, new_name, who)
            st.rerun()
        cid = None
    else:
        cid = options[pick]
    as_of = st.date_input("Check as of", value=date.today(),
                          help="The checklist asks for the 3 finished years and 12 months "
                               "before this date.")
    use_ai = st.checkbox("Ask Claude about files the rules can't sort",
                         value=ai_assist.available(), disabled=not ai_assist.available(),
                         help="Needs ANTHROPIC_API_KEY in .env. Claude only sees redacted text.")

if not who:
    st.info("Type your name in the sidebar first. Every upload and view is logged with it.")
    st.stop()
if cid is None:
    st.info("Pick a business in the sidebar, or start a new one.")
    st.stop()

c = store.client(conn, cid)
st.subheader(c["name"] + ("  ·  SYNTHETIC practice data" if c["is_synthetic"] else ""))

# ---- upload ------------------------------------------------------------------------------
with st.form("upload", clear_on_submit=True):
    files = st.file_uploader("Drag and drop files here", accept_multiple_files=True,
                             type=["pdf", "xlsx", "xlsm", "csv", "tsv", "txt", "docx",
                                   "jpg", "jpeg", "png", "heic"])
    sent = st.form_submit_button("Read these files", type="primary")
if sent and files:
    hidden = unsure = 0
    with st.spinner(f"Reading {len(files)} file(s)..."):
        for f in files:
            doc_id = pipeline.process(conn, cid, f.name, f.getvalue(), who, use_ai=use_ai)
            d = store.document(conn, doc_id)
            hidden += sum(d["redactions"].values())
            unsure += d["needs_human"]
    msg = f"Read {len(files)} file(s). Hid {hidden} sensitive number(s)."
    st.success(msg + (f" {unsure} need a person to look at." if unsure else ""))

docs = store.documents(conn, cid)
# Streamlit reruns this script on every click; log a view once, not once per rerun.
if st.session_state.get("logged_list") != (who, cid):
    store.log(conn, who, "view list", cid)
    st.session_state["logged_list"] = (who, cid)

# ---- checklist ---------------------------------------------------------------------------
items, warnings = checklist.build(docs, as_of)
left, right = st.columns(2)
with left:
    n_missing = sum(not i.have for i in items)
    st.markdown(f"#### Sell-ready checklist · {n_missing} missing")
    for i in items:
        st.markdown(f"{'✅' if i.have else '❌'} **{i.label}**"
                    + (f" — {i.detail}" if i.detail and not i.have else ""))
with right:
    st.markdown(f"#### Things to ask the owner · {len(warnings)}")
    for w in warnings:
        st.markdown(f"- {w}")
    if not warnings:
        st.caption("Nothing yet.")

# ---- what we received (editable type, so a person can fix a wrong guess) ------------------
st.markdown("#### What we received")
if not docs:
    st.caption("No files yet.")
else:
    labels = DOC_TYPES
    code_of = {v: k for k, v in labels.items()}
    table = pd.DataFrame([{
        "id": d["id"],
        "File": d["original_name"],
        "Type": labels[d["doc_type"]],
        "Years": ", ".join(map(str, d["years"])),
        "Months": ", ".join(d["months"]),
        "Hidden": sum(d["redactions"].values()),
        "Sorted by": d["sorted_by"],
        "Check": ("needs a person" if d["needs_human"] else "")
                 + (f"same file as {d['duplicate_of']}" if d["duplicate_of"] else ""),
    } for d in docs])
    edited = st.data_editor(
        table, hide_index=True, width="stretch", key=f"docs_{cid}",
        disabled=["id", "File", "Hidden", "Sorted by", "Check"],
        column_config={"id": None,
                       "Type": st.column_config.SelectboxColumn(options=list(labels.values()),
                                                                required=True),
                       "Years": st.column_config.TextColumn(help="e.g. 2024"),
                       "Months": st.column_config.TextColumn(help="e.g. 2025-03, 2025-04")})
    changed = [(d, row) for d, (_, row) in zip(docs, edited.iterrows())
               if code_of[row["Type"]] != d["doc_type"]
               or row["Years"] != ", ".join(map(str, d["years"]))
               or row["Months"] != ", ".join(d["months"])]
    if changed and st.button(f"Save {len(changed)} correction(s)"):
        for d, row in changed:
            store.relabel(conn, d["id"], code_of[row["Type"]],
                          [int(y) for y in re.findall(r"20\d{2}", row["Years"] or "")],
                          re.findall(r"20\d{2}-\d{2}", row["Months"] or ""), who)
        st.rerun()

    # ---- read one file's redacted text ----------------------------------------------------
    st.markdown("#### Read a file (cleaned-up text)")
    names = {f"{d['original_name']}  (#{d['id']})": d for d in docs}
    choice = st.selectbox("File", ["--"] + list(names), label_visibility="collapsed")
    if choice != "--":
        d = names[choice]
        if st.session_state.get("logged_file") != (who, d["id"]):
            store.log(conn, who, "view file", cid, d["id"])
            st.session_state["logged_file"] = (who, d["id"])
        st.caption(f"{DOC_TYPES[d['doc_type']]} · {d['reason']}")
        if d["human_reason"]:
            st.warning(d["human_reason"])
        st.text(d["redacted_text"] or "(no readable text)")

with st.expander("Access log (who did what)"):
    st.dataframe(pd.DataFrame(store.access_log(conn, cid)), hide_index=True,
                 width="stretch")
