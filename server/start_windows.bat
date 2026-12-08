@echo off
rem Start the MQTT broker and the recorder on Windows (double-click to run).
rem One-time setup: Mosquitto installed in the default folder, its Windows service disabled,
rem firewall open for TCP 1883 and 8000, and: pip install -r server\requirements.txt
cd /d "%~dp0.."

echo This computer's IPv4 addresses (MQTT_HOST in config.h must match the Wi-Fi one):
ipconfig | findstr /i "IPv4"
echo.

start "Mosquitto broker" "C:\Program Files\mosquitto\mosquitto.exe" -c server\mosquitto.conf -v
timeout /t 2 /nobreak >nul
start "Recorder" cmd /k python server\recorder.py

echo Broker and recorder started in their own windows. Phone page: http://^<IPv4 above^>:8000
pause
