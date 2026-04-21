Output auth_login.gif

Set FontSize 14
Set Width 1200
Set Height 600
Set Theme "Dracula"

# Authenticate
Type "smartbroker auth login" Sleep 500ms Enter
Sleep 5s

# Verify status
Type "smartbroker auth status" Sleep 500ms Enter
Sleep 2s

# Browse portfolios
Type "smartbroker portfolios list" Sleep 500ms Enter
Sleep 3s
