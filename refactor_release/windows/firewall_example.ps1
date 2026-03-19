# Allow only bot public port inbound
New-NetFirewallRule `
  -DisplayName "FeishuBillBot-8000-In" `
  -Direction Inbound `
  -Protocol TCP `
  -LocalPort 8000 `
  -Action Allow

# Optional: block admin port inbound (keep localhost only)
New-NetFirewallRule `
  -DisplayName "FeishuBillBot-8001-Block-In" `
  -Direction Inbound `
  -Protocol TCP `
  -LocalPort 8001 `
  -Action Block

