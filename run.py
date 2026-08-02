import json
import os
import shutil
import subprocess

source_path = "D:\\CLion\\project\\CHelper-Core"

# read metadata
print("reading metadata...")
with open(
    f"{source_path}\\CHelper-Android\\app\\build\\outputs\\apk\\release\\output-metadata.json",
    "r",
    encoding="utf-8",
) as file:
    metadata = json.load(file)
version_code = metadata["elements"][0]["versionCode"]
version_name = metadata["elements"][0]["versionName"]
output_file = metadata["elements"][0]["outputFile"]

# read changelog
print("reading changelog...")
with open(
    f"{source_path}\\CHelper-Android\\app\\src\\main\\assets\\about\\release_note.txt",
    "r",
    encoding="utf-8",
) as file:
    changelog = file.read()
version_changelog = "\n".join(changelog.split("\n\n")[0].split("\n")[1:])

# generate archive files
print("generating archive files...")
shutil.copytree(
    f"{source_path}\\CHelper-Android\\app\\build\\outputs",
    f".\\CHelper-Android\\CHelper-{version_name}",
    dirs_exist_ok=True,
)
shutil.copyfile(
    f"{source_path}\\CHelper-Android\\app\\build\\outputs\\apk\\release\\{output_file}",
    f".\\CHelper-Android\\CHelper-{version_name}.apk",
)

# generate api files
print("generating api files...")
shutil.copyfile(
    f"{source_path}\\CHelper-Android\\app\\build\\outputs\\apk\\release\\{output_file}",
    ".\\api\\CHelper-latest.apk",
)
with open(".\\api\\apk-latest.json", "w", encoding="utf-8") as file:
    json.dump(
        {
            "version": version_name,  # deprecated
            "version_code": version_code,
            "version_name": version_name,
            "link": "https://www.yanceymc.cn/api/chelper/CHelper-latest.apk",
            "changelog": version_changelog,
        },
        file,
        indent=4,
    )

# generate document changelog
print("generating document changelog...")
document_release_notes = "# CHelper 更新日志\n\n" + changelog
with open(
    f"{source_path}\\CHelper-Doc\\src\\chelper-release-notes.md", "r", encoding="utf-8"
) as file:
    last_document_changelog = file.read()
if last_document_changelog != document_release_notes:
    with open(
        f"{source_path}\\CHelper-Doc\\src\\chelper-release-notes.md",
        "w",
        encoding="utf-8",
    ) as file:
        file.write(document_release_notes)

# generate qq group files
print("generating qq group files...")
shutil.rmtree(".\\qq", ignore_errors=True)
os.mkdir(".\\qq")
shutil.copyfile(
    f"{source_path}\\CHelper-Android\\app\\build\\outputs\\apk\\release\\{output_file}",
    f".\\qq\\CHelper-{version_name}.Apk",
)
with open(".\\qq\\release_note.txt", "w", encoding="utf-8") as file:
    file.write(changelog.split("\n\n")[0])

# upload
print("uploading...")
subprocess.run(["git", "add", "."], check=True)
subprocess.run(["git", "commit", "-m", f"bump version {version_name}"], check=True)
# subprocess.run(["git", "push"], check=True)
