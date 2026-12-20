# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with the YouTube Downloader repository.

## Development Commands

### Running the Application
- **GUI Application**: `python download.pyw`
- **CLI Application**: `python cli.py <URL> [options]`
  - Options: `--output-dir/-o`, `--audio`, `--thumbnail`, `--retries`

### Building the Application
- **Standalone Executable**: `python build.py` (creates YT-Downloader.exe in dist/)
- **Windows Installer**: `python build.py` (also creates Setup-YTDownloader.exe)
- **Manual PyInstaller**: 
  - App: `pyinstaller YT-Downloader.spec`
  - Installer: `pyinstaller Setup.spec`

### Running Tests
- **All Tests**: `pytest tests/`
- **Specific Test**: `pytest tests/test_utils.py`
- **With Coverage**: `pytest --cov=tests`

### Dependency Management
- **Install Requirements**: `pip install -r requirements.txt`
- **FFmpeg Check**: The app automatically checks for FFmpeg on startup and offers to install it if missing
- **Manual FFmpeg Installation**: Use platform-specific commands (winget, brew, apt, etc.)

## Project Structure

### Core Components
- **download.pyw**: Main GUI application using CustomTkinter
- **cli.py**: Command-line interface for headless operation
- **build.py**: Build script that creates executables and installer
- **YT-Downloader.spec**: PyInstaller specification for main application
- **Setup.spec**: PyInstaller specification for Windows installer

### Key Modules
- **settings_manager.py**: Handles user settings persistence (JSON in ~/.yt_downloader/)
- **logger_config.py**: Configures rotating file logging to ~/.yt_downloader/logs/app.log
- **dependency_manager.py**: Checks and installs FFmpeg dependencies
- **utils.py**: Contains sanitize_filename and other utility functions
- **updater.py**: Handles application update checking and installation

### Features Implemented
- Video/audio/thumbnail downloads from YouTube
- Playlist and subtitle support
- Modern CustomTkinter UI with light/dark themes
- Dependency management (FFmpeg auto-install)
- Update checking via GitHub releases
- Download history tracking
- Post-download actions (open file/folder, shutdown)
- Advanced settings (codec selection, playlist options, etc.)

## Development Guidelines

### Code Style
- Follow existing code style in the repository
- Use type hints where beneficial
- Add logging for important operations using the established logger
- Handle exceptions gracefully with user-friendly messages

### Adding Features
1. **Settings**: Add new settings to SettingsManager.defaults and save/load them
2. **UI Elements**: Add to download.pyw using CustomTkinter components
3. **Backend Logic**: Implement in download.pyw methods or create new utility modules
4. **Testing**: Add tests in tests/ directory following pytest conventions

### Building Considerations
- The application uses PyInstaller with onefile and windowed options
- CustomTkinter requires special handling in .spec files (see datas section)
- FFmpeg is not bundled; users must install it separately (handled by dependency manager)
- Version numbers are managed in download.pyw (VERSION constant) and should be updated for releases

### Testing Guidelines
- Unit tests go in tests/ directory
- Mock external dependencies (yt_dlp, network calls) in tests
- Test both GUI and CLI functionality
- Ensure tests pass before submitting changes

## Important Notes
- The application stores user data in ~/.yt_downloader/
- Logs are stored in ~/.yt_downloader/logs/app.log
- Download history is maintained in settings.json
- First launch may trigger FFmpeg installation prompt
- Updates are checked via GitHub releases API
- The application supports both portable executable and installer distribution

## Troubleshooting
- Check logs at ~/.yt_downloader/logs/app.py for errors
- Ensure FFmpeg is installed and in PATH for full functionality
- If downloads fail, try enabling "Safe Mode" in Advanced Settings
- For update issues, check internet connection and GitHub API access

<!-- entire-agent:begin -->
Read .entire/agent-guide.md for this repository's workflow, source inspection, and verification guidance.
@.entire/agent-guide.md
<!-- entire-agent:end -->
