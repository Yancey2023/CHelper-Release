import os
import shutil
import subprocess
import json

original_dir = os.getcwd()
chelper_android_source_path = 'D:\\AS\\project\\CHelper-Android'
blog_source_path = 'D:\\VS Code\\project\\blog'

# build apk
print('building apk...')
os.chdir(chelper_android_source_path)
shutil.rmtree('.\\app\\build\\outputs', ignore_errors=True)
subprocess.run(['gradlew.bat', 'assembleRelease'], check=True)
os.chdir(original_dir)

# read metadata
print('reading metadata...')
with open(f'{chelper_android_source_path}\\app\\build\\outputs\\apk\\release\\output-metadata.json', 'r') as file:
    metadata = json.load(file)
version_code = metadata['elements'][0]['versionCode']
version_name = metadata['elements'][0]['versionName']
output_file = metadata['elements'][0]['outputFile']

# read changelog
print('reading changelog...')
with open(f'{chelper_android_source_path}\\app\\src\\main\\assets\\about\\release_note.txt', 'r') as file:
    changelog = file.read()
version_changelog = '\n'.join(changelog.split('\n\n')[0].split('\n')[1:])

# genreate archive files
print('generating archive files...')
shutil.copytree(f'{chelper_android_source_path}\\app\\build\\outputs', f'.\\CHelper-Android\\CHelper-{version_name}', dirs_exist_ok=True)
shutil.copyfile(f'{chelper_android_source_path}\\app\\build\\outputs\\apk\\release\\{output_file}', f'.\\CHelper-Android\\{output_file}')

# generate api files
print('generating api files...')
shutil.copyfile(f'{chelper_android_source_path}\\app\\build\\outputs\\apk\\release\\{output_file}', f'.\\api\\apk\\{output_file}')
shutil.copyfile(f'{chelper_android_source_path}\\app\\build\\outputs\\apk\\release\\{output_file}', f'.\\api\\CHelper-latest.apk')
shutil.copyfile(f'{chelper_android_source_path}\\app\\src\\main\\assets\\about\\release_note.txt', f'.\\api\\changelog.txt')
with open(f'.\\api\\apk-latest.json', 'w') as file:
    json.dump({
        'version': version_name,# depracated
        'version_code': version_code,
        'version_name': version_name,
        'link': f'https://www.yanceymc.cn/api/chelper/apk/{output_file}',
        'changelog': version_changelog
    }, file, indent=4)

# genreate blog changelog
print('generating blog changelog...')
blog_release_notes = '''---
title: CHelper更新日志
date: 2025-05-31 04:57:32
tags: CHelper
---

''' + changelog
with open(f'{blog_source_path}\\source\\_posts\\chelper-release-notes.md', 'r') as file:
    last_blog_changelog = file.read()
if last_blog_changelog != blog_release_notes:
    with open(f'{blog_source_path}\\source\\_posts\\chelper-release-notes.md', 'w') as file:
        file.write(blog_release_notes)
    os.chdir(blog_source_path)
    os.system('git add .')
    os.system('git commit -m "update chelper-release-notes"')
    os.system('git push')
    os.chdir(original_dir)

# genreate qq group files
print('generating qq group files...')
shutil.rmtree('.\\qq', ignore_errors=True)
os.mkdir('.\\qq')
shutil.copyfile(f'{chelper_android_source_path}\\app\\build\\outputs\\apk\\release\\{output_file}', f'.\\qq\\{output_file.replace(".apk", ".Apk")}')
with open(f'.\\qq\\release_note.txt', 'w') as file:
    file.write(changelog.split('\n\n')[0])

# upload
print('uploading...')
os.system('git add .')
os.system('git commit -m "release version {version_name}')
os.system('git push')
