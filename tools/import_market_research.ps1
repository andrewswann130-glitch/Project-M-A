# Load the Sept 17 competitor / price / offer sources into the evidence store.
# Run from the repo root in PowerShell. Idempotent: re-running reports duplicates, inserts nothing new.
$env:PYTHONPATH = "tools"
$py = ".venv\Scripts\python.exe"

& $py -m evidence_importer import --file evidence\research\marshland_ai_audit.txt        --subject "Marshland Software AI Audit"       --kind competitor
& $py -m evidence_importer import --file evidence\research\densitylabs_ai_audit.txt      --subject "Density Labs AI Audit"             --kind competitor
& $py -m evidence_importer import --file evidence\research\hivergent_assessment_cost.txt --subject "HiVergent AI assessment"           --kind price
& $py -m evidence_importer import --file evidence\research\zapier_pricing.txt            --subject "Zapier (DIY substitute)"           --kind price
& $py -m evidence_importer import --file evidence\research\bill_ap_pricing.txt           --subject "BILL Accounts Payable"             --kind price
& $py -m evidence_importer import --file evidence\research\aplosai_agency_vs_diy.txt     --subject "Aplos AI agency build pricing"     --kind price
& $py -m evidence_importer import --file evidence\research\turnstone_home.txt            --subject "Turnstone deal screening"          --kind competitor
& $py -m evidence_importer import --file evidence\research\searchfindr_home.txt          --subject "SearchFindr"                       --kind competitor
& $py -m evidence_importer import --file evidence\research\devaland_deal_os.txt          --subject "Devaland Deal OS"                  --kind competitor
& $py -m evidence_importer import --file evidence\research\leanrs_private_markets.txt    --subject "Lean Research (offer only)"        --kind offer

& $py -m evidence_importer report
& $py -m evidence_importer export
