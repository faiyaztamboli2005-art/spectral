# Running on a Windows laptop

Double-clicking a `.py` file does not run this project: Windows either flashes a console window and closes it, or opens nothing,
and the code needs Linux features (g++, threads, POSIX clocks). Use WSL2 Ubuntu, which Windows runs inside a normal terminal.

1. Open the **Ubuntu** app from the Start menu (install with `wsl --install -d Ubuntu` in an administrator PowerShell if missing).
2. Copy the zip into Ubuntu and unpack it (replace `YOURNAME`):
   `cp /mnt/c/Users/YOURNAME/Downloads/spectral_poc_v2.zip ~ && cd ~ && unzip spectral_poc_v2.zip && cd spectral_poc_v2`
3. Install the tools once: `sudo apt update && sudo apt install -y g++ python3-pip unzip && pip install numpy pytest matplotlib --break-system-packages`
4. Run: `make test`, then `make demo`, then `make results`.
5. To read or edit the code, install VS Code on Windows and the "WSL" extension, then run `code .` inside the project folder in Ubuntu.
   (Right-click a `.py` file and choose Open with, then pick VS Code or Notepad, to read it without running it.)
6. Keep the project inside the Ubuntu home folder (`~`), not under `/mnt/c`, for correct timing and file permissions.
