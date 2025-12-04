#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Automated Git Push Tool
========================
This script automates the process of initializing a git repository,
committing files, and pushing to GitHub.

Features:
- Selective file staging (choose which files to commit)
- Branch selection and creation
- Interactive file selection with multi-select

Usage:
    python auto_git_push.py

The script will prompt you for necessary information.

Created by Branden Thomas 2025 !!
"""

import subprocess
import sys
import os
from pathlib import Path

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except AttributeError:
        # For older Python versions
        import codecs
        sys.stdout = codecs.getwriter('utf-8')(sys.stdout.buffer, 'strict')
        sys.stderr = codecs.getwriter('utf-8')(sys.stderr.buffer, 'strict')


def run_command(command, shell=True, check=True):
    """Run a shell command and return the result."""
    try:
        result = subprocess.run(
            command,
            shell=shell,
            check=check,
            capture_output=True,
            text=True
        )
        return result.stdout.strip(), result.stderr.strip(), result.returncode
    except subprocess.CalledProcessError as e:
        return e.stdout.strip(), e.stderr.strip(), e.returncode


def is_git_repo():
    """Check if current directory is already a git repository."""
    _, _, returncode = run_command("git rev-parse --git-dir", check=False)
    return returncode == 0


def get_git_status():
    """Get current git status."""
    stdout, _, _ = run_command("git status --porcelain")
    return stdout


def get_changed_files():
    """Get a list of changed, untracked, and modified files."""
    # Don't use run_command here because strip() corrupts the format
    result = subprocess.run(
        "git status --porcelain",
        shell=True,
        capture_output=True,
        text=True
    )
    stdout = result.stdout

    if not stdout:
        return []

    files = []
    for line in stdout.splitlines():
        if len(line) > 2:
            # Git porcelain format: XY filename
            # X = staging area status, Y = working tree status
            # Position 2 is always a space separator
            status = line[:2]
            # Skip the status (2 chars) and the space (position 2)
            filepath = line[3:]

            if filepath:  # Only add if we have a valid filepath
                files.append({
                    'status': status,
                    'path': filepath,
                    'display': f"[{status}] {filepath}"
                })
    return files


def get_branches():
    """Get list of all branches."""
    stdout, _, returncode = run_command("git branch -a", check=False)
    if returncode != 0:
        return []

    branches = []
    for line in stdout.splitlines():
        branch = line.strip().replace('* ', '')
        if not branch.startswith('remotes/'):
            branches.append(branch)
    return branches


def get_current_branch():
    """Get the current branch name."""
    stdout, _, _ = run_command("git branch --show-current")
    return stdout if stdout else "master"


def select_files_interactive(files):
    """Interactive file selection."""
    if not files:
        print("No files to select.")
        return []

    print("\nAvailable files:")
    print("=" * 60)
    for idx, file_info in enumerate(files, 1):
        print(f"{idx}. {file_info['display']}")
    print("=" * 60)

    print("\nFile status codes:")
    print("  M  = Modified")
    print("  A  = Added")
    print("  D  = Deleted")
    print("  ?? = Untracked")
    print("  R  = Renamed")
    print()

    print("Select files to stage:")
    print("  - Enter numbers separated by commas (e.g., 1,3,5)")
    print("  - Enter 'all' to select all files")
    print("  - Enter 'none' to skip file selection")

    while True:
        selection = input("\nYour selection: ").strip().lower()

        if selection == 'none':
            return []

        if selection == 'all':
            return [f['path'] for f in files]

        try:
            indices = [int(x.strip()) for x in selection.split(',')]
            selected_files = []

            for idx in indices:
                if 1 <= idx <= len(files):
                    selected_files.append(files[idx - 1]['path'])
                else:
                    print(f"✗ Invalid selection: {idx}")
                    raise ValueError()

            if selected_files:
                print(f"\n✓ Selected {len(selected_files)} file(s):")
                for f in selected_files:
                    print(f"  - {f}")
                return selected_files

        except (ValueError, IndexError):
            print("✗ Invalid input. Please try again.")
            continue


def select_or_create_branch():
    """Allow user to select existing branch or create new one."""
    current = get_current_branch()
    branches = get_branches()

    print(f"\nCurrent branch: {current}")

    if branches:
        print("\nAvailable branches:")
        for idx, branch in enumerate(branches, 1):
            marker = " (current)" if branch == current else ""
            print(f"  {idx}. {branch}{marker}")

    print("\nBranch options:")
    print("  - Press Enter to use current branch")
    print("  - Enter branch number to switch")
    print("  - Enter 'new' to create a new branch")

    choice = input("\nYour choice: ").strip()

    if not choice:
        return current

    if choice.lower() == 'new':
        new_branch = input("Enter new branch name: ").strip()
        if not new_branch:
            print("✗ Invalid branch name. Using current branch.")
            return current

        # Create and checkout new branch
        _, stderr, returncode = run_command(f"git checkout -b {new_branch}", check=False)
        if returncode != 0:
            print(f"✗ Error creating branch: {stderr}")
            return current

        print(f"✓ Created and switched to branch: {new_branch}")
        return new_branch

    try:
        idx = int(choice)
        if 1 <= idx <= len(branches):
            selected_branch = branches[idx - 1]
            if selected_branch != current:
                _, stderr, returncode = run_command(f"git checkout {selected_branch}", check=False)
                if returncode != 0:
                    print(f"✗ Error switching branch: {stderr}")
                    return current
                print(f"✓ Switched to branch: {selected_branch}")
            return selected_branch
        else:
            print("✗ Invalid selection. Using current branch.")
            return current
    except ValueError:
        print("✗ Invalid input. Using current branch.")
        return current


def main():
    print("=" * 60)
    print("AUTOMATED GIT PUSH TOOL")
    print("=" * 60)
    print()

    # Check current directory
    current_dir = os.getcwd()
    print(f"Current directory: {current_dir}")
    print()

    # Step 1: Check if already a git repo
    if is_git_repo():
        print("✓ Git repository already initialized")

        # Check if there are changes to commit
        status = get_git_status()
        if not status:
            print("✓ No changes to commit - working directory clean")

            push_anyway = input("\nPush to remote anyway? (y/n): ").strip().lower()
            if push_anyway != 'y':
                print("\nExiting...")
                return
        else:
            print(f"✓ Found {len(status.splitlines())} file(s) with changes")
    else:
        print("⚠ Not a git repository")
        init = input("Initialize git repository? (y/n): ").strip().lower()

        if init != 'y':
            print("\nExiting...")
            return

        # Initialize git
        print("\nInitializing git repository...")
        stdout, stderr, returncode = run_command("git init")

        if returncode != 0:
            print(f"✗ Error initializing git: {stderr}")
            return

        print("✓ Git repository initialized")

        # Check for safe.directory issues on Windows
        _, stderr, returncode = run_command("git status", check=False)
        if returncode != 0 and "dubious ownership" in stderr:
            print("\n⚠ Fixing git ownership configuration...")
            run_command(f'git config --global --add safe.directory "{current_dir}"')
            print("✓ Git ownership configured")

    print()

    # Step 2: Remote repository setup (ask early)
    print("Remote Repository Setup")
    print("-" * 60)

    # Check if remote already exists
    stdout, _, returncode = run_command("git remote get-url origin", check=False)

    remote_configured = False
    if returncode == 0:
        print(f"Detected existing remote: {stdout}")
        print()

        while True:
            print("Do you want to:")
            print("  [K] Keep this remote and continue")
            print("  [C] Change to a different remote URL")
            print("  [S] Skip remote setup (local commit only)")

            choice = input("\nYour choice (K/C/S): ").strip().upper()

            if choice == 'S':
                print("\n✓ Will commit locally only (no push)")
                remote_configured = False
                break

            elif choice == 'C':
                print("\nEnter the new GitHub repository URL.")
                print("Examples:")
                print("  - https://github.com/username/repo")
                print("  - git@github.com:username/repo.git")
                github_url = input("\nGitHub repository URL: ").strip()

                if not github_url:
                    print("✗ No URL provided. Please try again.")
                    continue

                # Ensure .git extension for https URLs
                if github_url.startswith('https://') and not github_url.endswith('.git'):
                    github_url += '.git'

                run_command(f"git remote set-url origin {github_url}")
                print(f"✓ Remote updated to: {github_url}")
                remote_configured = True
                break

            elif choice == 'K':
                print(f"✓ Confirmed - using remote: {stdout}")
                remote_configured = True
                break

            else:
                print("✗ Invalid choice. Please enter K, C, or S.")
                continue

    else:
        print("No remote repository configured yet.")
        print("\nTo push your code to GitHub, you need to provide a repository URL.")
        print("\nExamples:")
        print("  - https://github.com/username/repo")
        print("  - git@github.com:username/repo.git")
        print("\nTip: Create a new repository on GitHub first, then paste the URL here.")

        github_url = input("\nGitHub repository URL (or press Enter to skip): ").strip()

        if not github_url:
            print("\n✓ Will commit locally only (no push)")
            remote_configured = False
        else:
            # Ensure .git extension for https URLs
            if github_url.startswith('https://') and not github_url.endswith('.git'):
                github_url += '.git'

            stdout, stderr, returncode = run_command(f"git remote add origin {github_url}", check=False)

            if returncode != 0:
                if "already exists" in stderr:
                    print("⚠ Remote 'origin' already exists. Updating URL instead...")
                    run_command(f"git remote set-url origin {github_url}")
                    print(f"✓ Remote updated to: {github_url}")
                    remote_configured = True
                else:
                    print(f"✗ Error adding remote: {stderr}")
                    print("✓ Will continue with local commit only")
                    remote_configured = False
            else:
                print(f"✓ Remote 'origin' added successfully!")
                print(f"  {github_url}")
                remote_configured = True

    print()

    # Step 3: Branch selection
    print("Branch Selection")
    print("-" * 60)
    branch = select_or_create_branch()
    print()

    # Step 3: File selection and staging
    status = get_git_status()
    if status:
        print("File Selection")
        print("-" * 60)

        changed_files = get_changed_files()

        if not changed_files:
            print("✓ No changes to commit - working directory clean")
        else:
            selected_files = select_files_interactive(changed_files)

            if not selected_files:
                print("\n✓ No files selected for staging")
            else:
                print("\nStaging selected files...")

                # Stage each selected file
                for filepath in selected_files:
                    stdout, stderr, returncode = run_command(f'git add "{filepath}"')
                    if returncode != 0:
                        print(f"✗ Error adding {filepath}: {stderr}")
                        return

                print(f"✓ Staged {len(selected_files)} file(s)")
    else:
        print("✓ No changes to commit - working directory clean")
        push_anyway = input("\nPush to remote anyway? (y/n): ").strip().lower()
        if push_anyway != 'y':
            print("\nExiting...")
            return

    print()

    # Step 4: Commit
    # Check if there are staged changes
    stdout, _, _ = run_command("git diff --cached --name-only")
    has_staged_changes = bool(stdout.strip())

    if has_staged_changes:
        print("Creating commit...")
        commit_message = input("Enter commit message (or press Enter for default): ").strip()

        if not commit_message:
            commit_message = "Update project files"

        commit_cmd = f'git commit -m "{commit_message}"'

        stdout, stderr, returncode = run_command(commit_cmd)

        if returncode != 0:
            if "nothing to commit" in stdout or "nothing to commit" in stderr:
                print("✓ Nothing to commit - working directory clean")
            else:
                print(f"✗ Error committing: {stderr}")
                return
        else:
            print("✓ Commit created")
            print(f"   Message: {commit_message}")
    else:
        print("✓ No staged changes to commit")

    print()

    # Step 5: Push to GitHub (if remote is configured)
    if not remote_configured:
        print("=" * 60)
        print("✓ LOCAL COMMIT COMPLETE!")
        print("=" * 60)
        print("\nYour changes are committed locally but not pushed to GitHub.")
        print("To push later, run: git push -u origin <branch>")
        return

    print("Push to GitHub")
    print("-" * 60)

    confirm_push = input(f"Push to GitHub (branch: {branch})? (y/n): ").strip().lower()

    if confirm_push != 'y':
        print("\n✓ Changes committed locally (not pushed)")
        return

    print(f"\nPushing to remote (this may take a moment)...")
    stdout, stderr, returncode = run_command(f"git push -u origin {branch}", check=False)

    if returncode != 0:
        if "rejected" in stderr or "failed to push" in stderr:
            print(f"✗ Push rejected. You may need to pull first or force push.")
            print(f"   Error: {stderr}")

            force_push = input("\nForce push? (WARNING: This will overwrite remote) (y/n): ").strip().lower()
            if force_push == 'y':
                stdout, stderr, returncode = run_command(f"git push -u origin {branch} --force")
                if returncode != 0:
                    print(f"✗ Force push failed: {stderr}")
                    return
                print("✓ Force push successful")
            else:
                return
        else:
            print(f"✗ Error pushing: {stderr}")
            return

    print("✓ Successfully pushed to GitHub!")
    print()
    print("=" * 60)
    print("✓ ALL DONE!")
    print("=" * 60)

    # Get the remote URL for display
    stdout, _, _ = run_command("git remote get-url origin")
    repo_url = stdout.replace('.git', '') if stdout else 'your repository'
    print(f"\nYour files are now at: {repo_url}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n✗ Operation cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ Unexpected error: {e}")
        sys.exit(1)
