# Controlled portfolio maintenance

The public site is generated from the committed `docs/` directory of this repository. Treat GitHub as the authoritative public release; the earlier LocalWP installation is a preserved local archive and does not synchronise automatically. Never overwrite the public site from an older WordPress export. A WordPress mirror, if needed, is a separate, reviewed update with its own backup and regression test.

No new website content is introduced by installing these tools. The initial structured ledger is empty; historic content in the eight HTML pages is intentionally preserved, not guessed or reclassified. Only **approved public facts** belong in `records.json`. Do not put employment letters, certificates, full referee details, private project links, evidence, passwords, CV source files, draft proposals or backup material anywhere in the public repository. Store private evidence in local protected storage. Automated privacy pattern checks are only a preliminary guard, not a substitute for consent and a human review.

## Workflow

The owner supplies an achievement and supporting evidence. Review the original facts, date, current status and consequences for existing claims, PDF and affected pages. Decide which public facts may appear. Use the example proposal format in a private file **outside** the repository. Set `existing_claims_reviewed` to true only after checking the current public pages and CV. Use a stable ID; update an existing managed record with the same ID rather than creating a duplicate. For legacy claims (for example a fellowship currently described as ongoing), use `update-existing` with exact text replacements in each affected page and check every related statement, including the PDF.

The category determines the managed update sections. Employment: Home, About, Experience, CV. Fellowship/award: About, Experience, CV. Project: Home, Projects, CV. Publication: Research, CV. Qualification: Home, About, CV. Certification: Technical Skills, CV. Professional link: Contact. Other existing passages can be corrected by explicit replacements. The builder does not infer expertise, outcomes, professional titles, or facts about projects. It only repeats the approved structured record and explicitly requested text corrections. The existing main-content layout, site header, footer, styling and assets are preserved. A new section appears only on relevant pages when the first milestone is added.

For a substantial career achievement normally prepare a revised PDF in the original professional format (Times New Roman 12 pt, justified text, A4, no more than three pages, blue clickable links). Keep the privacy-safe filename on the website. Set `cv.action` to `replace`, provide the absolute path to a **reviewed privacy-safe** PDF outside the repository and set `reviewed` to true. The builder uses Poppler's pdfinfo, pdffonts and pdfdetach to check the page count, A4 size, genuine embedded Times New Roman fonts, absence of PDF encryption, JavaScript and attachments. It does not validate every font size, link, page's layout or the actual qualifications. Review those manually. If the CV genuinely does not need changing, retain it and document the reason.

## Run locally (Windows PowerShell)

From the existing `repository` checkout:

```powershell
git status --short --branch
git pull --ff-only
python -m unittest discover -s maintenance -p "test_*.py" -v
```

Prepare the proposal in a private directory outside the repository. For example, create a local copy of the deliberately unapproved template.

```powershell
$Private = Join-Path $env:USERPROFILE 'Portfolio-Automation\private-maintenance'
New-Item -ItemType Directory -Path $Private -Force | Out-Null
$Proposal = Join-Path $Private 'proposal.json'
if (-not (Test-Path -LiteralPath $Proposal)) {
    Copy-Item -LiteralPath '.\maintenance\example-proposal.json' -Destination $Proposal
}
# Edit and fact-check the proposal. Set existing_claims_reviewed only after review.
$Draft = Join-Path $Private ("draft-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
python .\maintenance\portfolio.py prepare $Proposal $Draft
# STOP if verification fails.
```

The tool produces a private candidate, a review.diff and a hash-bound receipt. It does not change the checkout. Use the existing Playwright/axe environment for QA.

```powershell
$Python = Join-Path $env:USERPROFILE 'Portfolio-Automation\portfolio-qa\.venv\Scripts\python.exe'
& $Python .\maintenance\qa.py $Draft
python .\maintenance\portfolio.py verify $Draft
Get-Content -LiteralPath (Join-Path $Draft 'review.diff')
```

The QA suite serves the candidate on a loopback address, not the public Internet. It checks eight pages at four viewport widths, automated WCAG 2.0/2.1 A/AA rules, overflow, footer presence, internal link responses, JavaScript/resource errors and actual CV download byte equality; it captures screenshots and inventories external destinations for manual review. No external site is visited by the preview browser. Some checks can require manual attention. Look at screenshots, check keyboard and screen reader behaviour, independently inspect the PDF, verify external links and approve the exact final content. If the draft changes, generate a fresh private candidate and run QA again. The apply step requires a passing browser receipt tied to the candidate's receipt hash; it also refuses a changed base or dirty tree.

Only after owner approval of the reviewed proposal:

```powershell
$ApprovedHash = (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Draft 'receipt.json')).Hash.ToLowerInvariant()
python .\maintenance\portfolio.py apply $Draft --approve $ApprovedHash
git diff --stat
git diff -- maintenance/records.json docs
```

Application changes only the approved local working-copy files; it does not commit or push. Review the diff, stage only the expected files listed in the receipt, commit and push **only when you approve the public release**. The normal GitHub Pages build publishes the main branch. Check the live pages and served PDF after deployment, and keep the previous commit and verified backup. Restore from the previous known-good commit through a new reviewed revert if a later release is defective. No force-push.

If a draft or browser QA fails, keep it private; do not apply or publish. The test suite uses fictional data in disposable repositories; it does not prove actual achievements, full WCAG compliance, public index coverage, or production integration with WordPress. The public release and local WordPress site remain separate.

