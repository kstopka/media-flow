import os
import subprocess

# Funkcja uruchamiająca polecenie odkrywania urządzeń i zwracająca jego wynik jako tekst
def run_discovery(*command: str, timeout: int | None = 10, preserve_paths: bool = False) -> str:
    if preserve_paths:
        result = subprocess.run(command, capture_output=True, timeout=timeout)
        output = os.fsdecode(result.stdout)
        if result.returncode:
            raise subprocess.CalledProcessError(
                result.returncode, command, output, result.stderr.decode(errors="replace")
            )
        return output

    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace", timeout=timeout, check=True
    )
    return result.stdout
