import numpy as np
from datetime import date


async def solar_calculation(bill_info, required_capacity, user_input_fields):
    

    todays_date = date.today().strftime("%d/%m/%Y")

    
    proposal_capacity = user_input_fields["proposal_capacity"]
    roof_type = user_input_fields["roof_type"]
    inverter = user_input_fields["inverter"]
    solar_panels = user_input_fields["solar_panels"]
    cost = user_input_fields["cost"]
    gst_cost = round(cost * 0.089,2)
    total_project_cost = round(cost + gst_cost, 2)
    
    subsidy_amount = user_input_fields["subsidy_amount"]
    project_cost = round(total_project_cost - subsidy_amount, 2)
    if subsidy_amount == 0:
        subsidy_amount = "None"
        
    per_kW_Landing_cost = round(project_cost/proposal_capacity,2)
    type_of_system = user_input_fields["type_of_system"]
    solar_pv_module = user_input_fields["solar_pv_module"]
    quantity = user_input_fields["quantity"]
    sgt_inverter = user_input_fields["sgt_inverter"]
    dc_cable = user_input_fields["dc_cable"]
    sms_remark = user_input_fields["sms_remark"]
    module_range = "610-630"
      
        
        
    quotation_information = {
    "proposal_capacity": proposal_capacity,
    "name": bill_info["name"].upper(),
    "consumer_no": bill_info["consumer_no"],
    "roof_type": roof_type,
    "address": bill_info["address"],
    "category": bill_info["category"].upper(),
    "required_capacity" : required_capacity,
    "inverter": inverter,
    "solar_panels": solar_panels,
    "cost": cost,
    "gst_cost": gst_cost,
    "total_project_cost": total_project_cost,
    "subsidy_amount": subsidy_amount,
    "project_cost": project_cost,
    "per_kW_Landing_cost": per_kW_Landing_cost,
    "type_of_system": type_of_system,
    "solar_pv_module": solar_pv_module,
    "quantity": quantity,
    "sgt_inverter": sgt_inverter,
    "phase": bill_info.get("phase") or "-",   # the bill may not show it
    "dc_cable": dc_cable,
    "sms_remark": sms_remark,
    "range": module_range,
    "date": todays_date 
    }
    
    return quotation_information
  
