import subprocess

# Funkcja uruchamiająca polecenie odkrywania urządzeń i zwracająca jego wynik jako tekst
def run_discovery(*command: str, timeout: int = 10) -> str:
    result = subprocess.run(
        command, capture_output=True, text=True, errors="replace", timeout=timeout, check=True
    )
    return result.stdout
