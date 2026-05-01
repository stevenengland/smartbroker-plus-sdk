Output auth_login.gif

Set FontSize 14
Set Width 1200
Set Height 600
Set Theme "Dracula"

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
