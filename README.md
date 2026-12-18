# Android apps

This repository contains two installable Android apps:

- **APK Downloader** accepts direct HTTPS `.apk` links, shows download progress, and opens Android's installer.
- **AI Studio App** is a WebView wrapper for [the provided AI Studio app](https://ai.studio/apps/44618b18-5694-41c1-93ed-459fd92aa901).

## Build

The Android project is in `android/`. Build both debug APKs with:

```sh
cd android
gradle assembleDebug
```

The APKs are written to `android/app/build/outputs/apk/debug/app-debug.apk` and `android/studioApp/build/outputs/apk/debug/studioApp-debug.apk`. GitHub Actions publishes them as separate artifacts.

## APK Downloader

Paste a direct HTTPS link ending in `.apk`, start the download, and tap the install icon when it completes. If prompted, allow APK installation from this app in Android settings, return to the app, and tap the install icon again.

Only install APKs from sources you trust. This app downloads files but does not inspect or verify their safety.
