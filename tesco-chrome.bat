@echo off
echo Launching Tesco Chrome profile with remote debugging...
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" ^
  --remote-debugging-port=9222 ^
  --user-data-dir="%USERPROFILE%\.chrome-tesco-profile" ^
  https://www.tesco.com
echo Chrome launched. Log into Tesco if prompted, then start Claude Code.
