#!/usr/bin/env python3
"""AWS waste audit: finds idle or forgotten resources and writes a web report.

Demo mode (default): reads sample_data.json, needs no AWS account.
Live mode (--live): reads your account with boto3, read-only calls only.
"""
import argparse, html, json, sys
from datetime import datetime, timezone

IDLE_CPU = 5.0          # running instance below this 7-day average CPU is "idle"
EBS_USD_GB = 0.08       # rough gp3 price per GB-month (check your region)
EIP_USD = 3.60          # rough idle public IPv4 cost per month


def load_demo(path):
    with open(path) as f:
        return json.load(f)


def load_live():
    import boto3  # imported here so demo mode works without it
    ec2 = boto3.client("ec2")
    cw = boto3.client("cloudwatch")
    data = {"ec2": [], "ebs": [], "eip": []}
    for res in ec2.describe_instances()["Reservations"]:
        for i in res["Instances"]:
            tags = {t["Key"]: t["Value"] for t in i.get("Tags", [])}
            cpu = None
            if i["State"]["Name"] == "running":
                from datetime import timedelta
                end = datetime.now(timezone.utc)
                pts = cw.get_metric_statistics(
                    Namespace="AWS/EC2", MetricName="CPUUtilization",
                    Dimensions=[{"Name": "InstanceId", "Value": i["InstanceId"]}],
                    StartTime=end - timedelta(days=7), EndTime=end,
                    Period=86400, Statistics=["Average"])["Datapoints"]
                if pts:
                    cpu = sum(p["Average"] for p in pts) / len(pts)
            data["ec2"].append({"id": i["InstanceId"], "name": tags.get("Name", ""),
                                "state": i["State"]["Name"], "type": i["InstanceType"],
                                "cpu_avg_7d": cpu, "tags": tags})
    for v in ec2.describe_volumes()["Volumes"]:
        att = v["Attachments"][0]["InstanceId"] if v["Attachments"] else None
        data["ebs"].append({"id": v["VolumeId"], "size_gb": v["Size"], "attached_to": att})
    for a in ec2.describe_addresses()["Addresses"]:
        data["eip"].append({"ip": a.get("PublicIp"), "associated_with": a.get("InstanceId")})
    return data


def audit(data):
    findings = []
    for i in data["ec2"]:
        if i["state"] == "stopped":
            findings.append(("medium", "EC2", i["id"], "Stopped instance. Its disks still cost money. Snapshot and terminate if unused.", 0.0))
        elif i["state"] == "running" and i.get("cpu_avg_7d") is not None and i["cpu_avg_7d"] < IDLE_CPU:
            findings.append(("medium", "EC2", i["id"], f"Running but idle: {i['cpu_avg_7d']:.1f}% average CPU over 7 days. Consider a smaller type or stopping it.", 0.0))
        if not i["tags"].get("Owner"):
            findings.append(("low", "EC2", i["id"], "No Owner tag. Nobody is accountable for this instance.", 0.0))
    for v in data["ebs"]:
        if not v["attached_to"]:
            findings.append(("high", "EBS", v["id"], f"Unattached {v['size_gb']} GB volume. Snapshot it, then delete.", v["size_gb"] * EBS_USD_GB))
    for a in data["eip"]:
        if not a["associated_with"]:
            findings.append(("high", "EIP", a["ip"], "Elastic IP not attached to anything. Release it.", EIP_USD))
    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: order[f[0]])
    return findings


def text_report(findings):
    lines = []
    for sev, kind, rid, msg, usd in findings:
        lines.append(f"[{sev.upper():6}] {kind:3} {rid}  {msg}" + (f"  (~${usd:.2f}/mo)" if usd else ""))
    total = sum(f[4] for f in findings)
    lines.append(f"\n{len(findings)} findings, about ${total:.2f}/month avoidable.")
    return "\n".join(lines)


def html_report(findings, source):
    total = sum(f[4] for f in findings)
    rows = "".join(
        f"<tr class='{s}'><td>{s}</td><td>{k}</td><td><code>{html.escape(str(r))}</code></td>"
        f"<td>{html.escape(m)}</td><td>{'$%.2f' % u if u else '-'}</td></tr>"
        for s, k, r, m, u in findings)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AWS Waste Audit</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;background:#f6f5f1;color:#111}}
main{{max-width:960px;margin:0 auto;padding:40px 20px}}
h1{{font-size:2rem;margin:0 0 4px}} .sub{{color:#555;margin:0 0 28px}}
.cards{{display:flex;gap:16px;margin-bottom:28px;flex-wrap:wrap}}
.card{{background:#fff;border:1px solid #ddd;padding:16px 20px;min-width:160px}}
.card b{{display:block;font-size:1.8rem}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #ddd}}
th,td{{text-align:left;padding:10px 12px;border-bottom:1px solid #eee;vertical-align:top;font-size:.92rem}}
th{{background:#111;color:#fff}} tr.high td:first-child{{color:#b00020;font-weight:700}}
tr.medium td:first-child{{color:#a65b00;font-weight:700}} tr.low td:first-child{{color:#555}}
footer{{margin-top:24px;color:#666;font-size:.85rem}}
</style></head><body><main>
<h1>AWS Waste Audit</h1>
<p class="sub">Source: {html.escape(source)} &middot; generated {now}</p>
<div class="cards"><div class="card"><b>{len(findings)}</b>findings</div>
<div class="card"><b>${total:.2f}</b>avoidable per month</div></div>
<table><tr><th>Severity</th><th>Type</th><th>Resource</th><th>What to do</th><th>~Cost/mo</th></tr>{rows}</table>
<footer>Learning project. Demo data is made up. Cost numbers are rough estimates.</footer>
</main></body></html>"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", help="scan your AWS account (read-only)")
    p.add_argument("--data", default="sample_data.json")
    p.add_argument("--html", help="write an HTML report to this path")
    a = p.parse_args()
    data = load_live() if a.live else load_demo(a.data)
    findings = audit(data)
    print(text_report(findings))
    if a.html:
        with open(a.html, "w") as f:
            f.write(html_report(findings, "your AWS account" if a.live else "sample_data.json (demo)"))
        print(f"wrote {a.html}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
