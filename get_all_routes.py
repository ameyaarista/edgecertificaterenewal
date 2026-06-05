

import json
import requests
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from requests.structures import CaseInsensitiveDict

# COLOR PALETTE
HEADER = "\033[95m"
OKBLUE = "\033[94m"
OKCYAN = "\033[96m"
OKGREEN = "\033[92m"
WARNING = "\033[93m"
FAIL = "\033[91m"
ENDC = "\033[0m"
BOLD = "\033[1m"
UNDERLINE = "\033[4m"

token = "Token XXYY"
vco_url = "https://vco301-syd1.velocloud.net/portal/"

ENTERPRISE_ID = NNN #<- Change this

def api_call(method, params):
    headers = CaseInsensitiveDict()
    headers["Authorization"] = token
    headers["Content-Type"] = "application/x-www-form-urlencoded"
    data = {
        "id": 0,
        "jsonrpc": "2.0",
        "method": method,
        "params": params,
    }
    try:
        resp = requests.post(vco_url, headers=headers, data=json.dumps(data))
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"{FAIL}API call failed: {e}{ENDC}")
        return None


def get_all_routes(enterprise_id: int, ip_version: str = "IPv4") -> dict:
    all_subnets = []
    profiles = []
    offset = 0

    print(f"{HEADER}{BOLD}Fetching routes for Enterprise ID {enterprise_id}...{ENDC}")

    while True:
        params = {
            "enterpriseId": enterprise_id,
            "filter": {
                "rules": [
                    {
                        "field": "ipVersion",
                        "op": "is",
                        "values": [ip_version],
                    }
                ],
            },
        }

        print(f"{OKCYAN}  Fetching offset {offset}...{ENDC}", end=" ")
        result = api_call("enterprise/getEnterpriseRouteTable", params)

        if result is None:
            print(f"{FAIL}No response — aborting.{ENDC}")
            break

        if "error" in result:
            print(f"{FAIL}API error: {result['error']}{ENDC}")
            break

        page = result.get("result", {})

        # Capture profiles from first page
        if not profiles and isinstance(page, dict):
            profiles = page.get("profiles", [])

        subnets = page.get("subnets", page) if isinstance(page, dict) else page

        if not subnets:
            print(f"{WARNING}Empty page — done.{ENDC}")
            break

        all_subnets.extend(subnets)
        print(f"{OKGREEN}got {len(subnets)} subnets (total so far: {len(all_subnets)}){ENDC}")

        if len(subnets) < PAGE_SIZE:
            break

        offset += PAGE_SIZE

    return {"profiles": profiles, "subnets": all_subnets}


def flatten_routes(data: dict) -> pd.DataFrame:
    profile_map = {p["id"]: p["name"] for p in data.get("profiles", [])}
    rows = []

    for subnet in data.get("subnets", []):
        ip_version = subnet.get("ipVersion", "")
        subnet_key = subnet.get("subnet", "")

        for exit_role, exits in [("preferred", subnet.get("preferredExits", [])),
                                  ("eligible",  subnet.get("eligableExits", []))]:
            for e in exits:
                rows.append({
                    "Subnet":        subnet_key,
                    "CIDR IP":       e.get("cidrIp", ""),
                    "CIDR Prefix":   e.get("cidrPrefix", ""),
                    "IP Version":    ip_version,
                    "Segment ID":    e.get("segmentId", ""),
                    "Route Type":    e.get("type", ""),
                    "Exit Type":     e.get("exitType", ""),
                    "Exit Role":     exit_role,
                    "Edge ID":       e.get("edgeId", ""),
                    "Edge Name":     e.get("edgeName", ""),
                    "Profile ID":    e.get("profileId", ""),
                    "Profile Name":  profile_map.get(e.get("profileId"), ""),
                    "Cost":          e.get("cost", ""),
                    "Advertise":     e.get("advertise", ""),
                    "Next Hop IP":   e.get("nextHopIp", ""),
                    "VLAN ID":       e.get("vlanId", ""),
                    "Order":         e.get("order", ""),
                })

    return pd.DataFrame(rows)


def export_excel(df: pd.DataFrame, output_file: str):
    df.to_excel(output_file, index=False, sheet_name="Routes")

    wb = load_workbook(output_file)
    ws = wb["Routes"]

    # Header styling
    for cell in ws[1]:
        cell.font = Font(name="Arial", bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", start_color="1F4E79")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30

    # Row colouring: green = preferred, yellow = eligible
    preferred_fill = PatternFill("solid", start_color="E2EFDA")
    eligible_fill  = PatternFill("solid", start_color="FFF2CC")
    exit_role_col  = next(c.column for c in ws[1] if c.value == "Exit Role")

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        fill = preferred_fill if row[exit_role_col - 1].value == "preferred" else eligible_fill
        for cell in row:
            cell.font = Font(name="Arial", size=10)
            cell.fill = fill

    # Column widths
    col_widths = {
        "Subnet": 22, "CIDR IP": 16, "CIDR Prefix": 12, "IP Version": 10,
        "Segment ID": 11, "Route Type": 12, "Exit Type": 10, "Exit Role": 10,
        "Edge ID": 9, "Edge Name": 22, "Profile ID": 11, "Profile Name": 32,
        "Cost": 7, "Advertise": 10, "Next Hop IP": 15, "VLAN ID": 10, "Order": 7,
    }
    for cell in ws[1]:
        ws.column_dimensions[cell.column_letter].width = col_widths.get(cell.value, 14)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    wb.save(output_file)


if __name__ == "__main__":
    data = get_all_routes(ENTERPRISE_ID)

    if data["subnets"]:
        df = flatten_routes(data)
        output_file = "enterprise_routes.xlsx"
        export_excel(df, output_file)
        print(f"\n{OKGREEN}{BOLD}Done — {len(df)} rows exported to {output_file}{ENDC}")
    else:
        print(f"{WARNING}No routes returned.{ENDC}")
