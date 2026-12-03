# aws-waste-audit

Finds forgotten AWS resources that cost money: unattached EBS volumes, unused Elastic IPs, stopped or idle EC2 instances, instances with no Owner tag. Prints a list and writes a web report.

Learning project. Demo mode uses made-up data, so it runs with no AWS account.

## Run it

    python audit.py --html index.html

Open `index.html` in a browser. Live page: https://rameshram6369.github.io/aws-waste-audit/

## Run on your own AWS account

    pip install boto3
    aws configure          # use a read-only IAM user
    python audit.py --live --html index.html

It only calls describe/get APIs. It never deletes anything.

## How it works

1. `load_demo` / `load_live` collect EC2, EBS and Elastic IP data.
2. `audit` applies simple rules (see the constants at the top for thresholds).
3. `html_report` renders the findings table.
4. `.github/workflows/audit.yml` runs the audit on every push (GitHub Actions).

## Honest limits

Cost figures are rough. Only EC2, EBS and EIP are checked, one region. Live mode is written but untested on a real account.

## Interview questions to practice

- Why does a stopped instance still cost money?
- Why use a read-only IAM user for this?
- How would you run this on a schedule across all regions?
