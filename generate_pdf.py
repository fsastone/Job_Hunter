import subprocess
import os
import sys

# Force UTF-8 for the current process output
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

def generate_pdf():
    yaml_path = os.path.join("backend", "resume_factory", "my_cv.yaml")
    
    if not os.path.exists(yaml_path):
        print(f"Error: {yaml_path} not found.")
        return

    print(f"Generating PDF from {yaml_path}...")
    
    rendercv_executable = os.path.join("gemini-agent", "Scripts", "rendercv.exe")
    
    # Create an environment with UTF-8 variables
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    try:
        # Run rendercv with the custom environment and explicit encoding for capture
        result = subprocess.run(
            [rendercv_executable, "render", yaml_path], 
            capture_output=True, 
            text=True, 
            check=True, 
            env=env,
            encoding='utf-8'
        )
        print("Success!")
        print(result.stdout)
    except subprocess.CalledProcessError as e:
        print("Error during PDF generation:")
        print(e.stderr)
        print(e.stdout)

if __name__ == "__main__":
    generate_pdf()
