Output demo.gif

Set FontSize 14
Set Width 1200
Set Height 700
Set Theme "Dracula"

Hide
Type `export PATH="$PWD/_demo:$PATH" PS1="$ "` Enter
Type "clear" Enter
Show

# Authenticate
Type "sbplus auth login" Sleep 500ms Enter
Sleep 1s
Type "prod" Sleep 200ms Enter
Sleep 500ms
Type "y" Sleep 200ms Enter
Sleep 5s

# Verify status
Type "sbplus auth status" Sleep 500ms Enter
Sleep 2s

# Browse portfolios
Type "sbplus portfolios list" Sleep 500ms Enter
Sleep 3s

# Approve a 2FA token (required for any mutation)
Type "sbplus auth 2fa create --wait" Sleep 500ms Enter
Sleep 4s

# Preview the order (calculate → calc.json)
Type "sbplus orders calculate \" Enter
Type "  --portfolio 8000000001 \" Enter
Type "  --isin US67066G1040 \" Enter
Type "  --exchange NAD \" Enter
Type "  --direction buy --units 1 \" Enter
Type "  --output json > calc.json" Enter
Sleep 3s

# Inspect the fee / settle preview
Type "jq '.orderData | {settleAmount, totalFee, tradeAmount}' calc.json" Enter
Sleep 2s

# Place — type 'n' at the prompt to abort (demo only, no real placement)
Type "sbplus orders place --portfolio 8000000001 --order-data-file calc.json" Enter
Sleep 2s
Type "n" Sleep 200ms Enter
Sleep 1s
