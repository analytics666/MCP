import os
import sys
from pathlib import Path

import streamlit as st

# find the folder that contains src/multi_mcp (works from ui/ or ui/components/)
here = Path(__file__).resolve()
for parent in here.parents:
    if (parent / "src" / "multi_mcp").is_dir():
        sys.path.insert(0, str(parent / "src"))
        break
else:
    raise RuntimeError(f"Could not find src/multi_mcp above {here}")

from multi_mcp.client.mcp_client import run_async, main, call_tool, resume_quotation
from multi_mcp.workdir import new_job_id, job_dir, remove_job
from auth import require_login   # ui/auth.py

BILL_TYPES = (".jpg", ".jpeg", ".png")
MAX_UPLOAD_MB = 10
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


@st.dialog("Quotation Details")
def quotation_dialog(pending):
    bill_info = pending["bill_info"]
    required_capacity = pending["required_capacity"]
    monthly_consumption = pending["monthly_consumption"]

    st.subheader("Solar Requirement")
    st.info(f"Required Solar Capacity: {required_capacity} kW")

    st.subheader("Quotation Details")
    proposal_capacity = st.selectbox("Proposal Capacity", [3.1, 3.5, 4.0, 5.0])
    roof_type = st.selectbox("Roof Type", ["RCC", "Metal", "Other"])
    inverter = st.selectbox("Inverter", ["Optimizer Based Inverter", "String Inverter"])
    solar_panels = st.selectbox("Solar Panels", ["TopCon DDR Module", "Other"])
    cost = st.number_input("Cost", min_value=0.0)
    subsidy_amount = st.number_input("Subsidy Amount", min_value=0.0)
    type_of_system = st.selectbox("Type of System", ["On-Grid", "Off-Grid", "Hybrid"])
    solar_pv_module = st.selectbox("Solar PV Module", ["Topcon Bi-Facial 610-630", "Other"])
    quantity = st.number_input("Quantity", min_value=1, step=1)
    sgt_inverter = st.selectbox("SGT Inverter", [1, 2, 3, 4, 5])
    dc_cable = st.text_input("DC Cable", value="4")
    sms_remark = st.text_input("SMS Remark", value="3")

    if st.button("Continue", type="primary"):
        user_input_fields = {
            "proposal_capacity": proposal_capacity,
            "roof_type": roof_type,
            "inverter": inverter,
            "solar_panels": solar_panels,
            "cost": cost,
            "subsidy_amount": subsidy_amount,
            "type_of_system": type_of_system,
            "solar_pv_module": solar_pv_module,
            "quantity": int(quantity),
            "sgt_inverter": str(sgt_inverter),
            "dc_cable": dc_cable,
            "sms_remark": sms_remark,
        }

        with st.spinner("Creating quotation..."):
            final = run_async(resume_quotation(
                bill_info, required_capacity, monthly_consumption, user_input_fields, pending["job_id"]
            ))

        if final.get("status") == "quotation_created":
            with open(final["path"], "rb") as f:
                pptx_bytes = f.read()
            remove_job(pending["job_id"])      # the file is in the chat now, delete the work folder

            # file lives inside the chat message so the button stays with it
            st.session_state.messages.append({
                "role": "assistant",
                "content": "✅ Quotation created.",
                "file": pptx_bytes,
            })
            st.session_state.pending = None
            st.rerun()
        else:
            st.error(f"Quotation could not be created: {final.get('error')}")


require_login()   # login page; the app below runs only after a successful login

st.title("Aviro")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending" not in st.session_state:
    st.session_state.pending = None  # analysed bill waiting for the form

for i, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message.get("file"):
            st.download_button(
                "⬇️ Download quotation (PPTX)",
                data=message["file"],
                file_name="quotation.pptx",
                mime=PPTX_MIME,
                key=f"download_{i}",
            )

user_input = st.chat_input(
    "Ask anything...",
    accept_file=True,
    file_type=["jpg", "jpeg", "png"],
)

open_form = False

if user_input:
    job_id = None        # every bill gets its own work folder, so users never mix up their files
    save_path = None
    upload_error = None
    user_text = user_input.text or ""

    if user_input.files:
        uploaded_file = user_input.files[0]
        extension = Path(uploaded_file.name).suffix.lower()
        user_text = user_text or f"📎 {uploaded_file.name}"

        if extension not in BILL_TYPES:
            upload_error = "Please upload the bill as a JPG or PNG picture."
        elif uploaded_file.size > MAX_UPLOAD_MB * 1024 * 1024:
            upload_error = f"The picture is too big. The maximum size is {MAX_UPLOAD_MB} MB."
        else:
            job_id = new_job_id()
            save_path = job_dir(job_id) / f"bill{extension}"
            save_path.write_bytes(uploaded_file.getbuffer())

    st.chat_message("user").markdown(user_text)

    if upload_error:
        reply = f"❌ {upload_error}"

    elif save_path:
        # electricity bill -> quotation workflow
        with st.spinner("Reading the electricity bill..."):
            result = run_async(call_tool("quotation", "analyze_bill", {"image_path": str(save_path)}))

        save_path.unlink(missing_ok=True)     # the picture is not needed any more

        if result.get("status") == "input_required":
            result["job_id"] = job_id
            st.session_state.pending = result
            open_form = True
            reply = "Bill analysed. Please fill in the quotation details."
        else:
            remove_job(job_id)
            reply = f"❌ Could not read the bill: {result.get('error')}"

    else:
        # any other question -> chat agent
        with st.spinner("Thinking..."):
            reply = run_async(main(user_input.text or ""))

    st.session_state.messages.append({"role": "user", "content": user_text})
    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.chat_message("assistant").markdown(reply)

if open_form:
    quotation_dialog(st.session_state.pending)
elif st.session_state.pending:
    # form was closed before it was finished -> let the salesman reopen it
    if st.button("📝 Fill quotation details"):
        quotation_dialog(st.session_state.pending)