package com.ultra.apkdownloader

import android.app.DownloadManager
import android.content.Context
import android.content.Intent
import android.content.ActivityNotFoundException
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.weight
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.InstallMobile
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.net.URI
import java.net.URISyntaxException

private const val APK_MIME_TYPE = "application/vnd.android.package-archive"
private const val DOWNLOAD_IDS_KEY = "download_ids"

private data class DownloadRecord(
    val id: Long,
    val title: String,
    val status: Int,
    val reason: Int,
    val downloadedBytes: Long,
    val totalBytes: Long
)

class MainActivity : ComponentActivity() {
    private val downloadManager by lazy {
        getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
    }
    private val preferences by lazy { getSharedPreferences("apk_downloads", MODE_PRIVATE) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                DownloaderScreen(
                    records = { loadDownloads() },
                    onDownload = { url -> enqueueDownload(url) },
                    onInstall = { id -> installDownload(id) },
                    onRemove = { id -> removeDownload(id) }
                )
            }
        }
    }

    private fun enqueueDownload(input: String): String? {
        val uri = try {
            URI(input.trim())
        } catch (_: URISyntaxException) {
            return "Enter a valid HTTPS APK URL."
        }

        if (!uri.scheme.equals("https", ignoreCase = true) ||
            uri.host.isNullOrBlank() ||
            uri.rawUserInfo != null ||
            !uri.rawPath.orEmpty().endsWith(".apk", ignoreCase = true)
        ) {
            return "Use a direct HTTPS link whose path ends in .apk."
        }

        val parsedUri = Uri.parse(uri.toASCIIString())
        val fileName = (parsedUri.lastPathSegment ?: "download.apk")
            .replace(Regex("[^A-Za-z0-9._-]"), "_")
            .take(100)
            .let { if (it.endsWith(".apk", ignoreCase = true)) it else "$it.apk" }
        val destination = "${System.currentTimeMillis()}-$fileName"
        val request = DownloadManager.Request(parsedUri)
            .setTitle(fileName)
            .setDescription("Downloading APK")
            .setMimeType(APK_MIME_TYPE)
            .setAllowedOverMetered(true)
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setDestinationInExternalFilesDir(
                this,
                Environment.DIRECTORY_DOWNLOADS,
                destination
            )

        val id = downloadManager.enqueue(request)
        val ids = preferences.getStringSet(DOWNLOAD_IDS_KEY, emptySet()).orEmpty().toMutableSet()
        ids.add(id.toString())
        preferences.edit().putStringSet(DOWNLOAD_IDS_KEY, ids).apply()
        return null
    }

    private fun loadDownloads(): List<DownloadRecord> {
        val ids = preferences.getStringSet(DOWNLOAD_IDS_KEY, emptySet()).orEmpty()
        return ids.mapNotNull { it.toLongOrNull() }.mapNotNull { id ->
            val cursor = downloadManager.query(DownloadManager.Query().setFilterById(id))
            cursor.use {
                if (!it.moveToFirst()) return@mapNotNull null
                DownloadRecord(
                    id = id,
                    title = it.getString(it.getColumnIndexOrThrow(DownloadManager.COLUMN_TITLE)),
                    status = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)),
                    reason = it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON)),
                    downloadedBytes = it.getLong(
                        it.getColumnIndexOrThrow(DownloadManager.COLUMN_BYTES_DOWNLOADED_SO_FAR)
                    ),
                    totalBytes = it.getLong(
                        it.getColumnIndexOrThrow(DownloadManager.COLUMN_TOTAL_SIZE_BYTES)
                    )
                )
            }
        }.sortedByDescending { it.id }
    }

    private fun installDownload(id: Long): String? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            startActivity(
                Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:$packageName")
                )
            )
            return null
        }

        val apkUri = downloadManager.getUriForDownloadedFile(id)
            ?: return "The downloaded file is unavailable. Remove it and download it again."
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(apkUri, APK_MIME_TYPE)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        return try {
            startActivity(installIntent)
            null
        } catch (_: ActivityNotFoundException) {
            "No Android package installer is available on this device."
        }
    }

    private fun removeDownload(id: Long) {
        downloadManager.remove(id)
        val ids = preferences.getStringSet(DOWNLOAD_IDS_KEY, emptySet()).orEmpty().toMutableSet()
        ids.remove(id.toString())
        preferences.edit().putStringSet(DOWNLOAD_IDS_KEY, ids).apply()
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun DownloaderScreen(
    records: () -> List<DownloadRecord>,
    onDownload: (String) -> String?,
    onInstall: (Long) -> String?,
    onRemove: (Long) -> Unit
) {
    var url by remember { mutableStateOf("") }
    var downloads by remember { mutableStateOf(records()) }
    var showSafetyNote by remember { mutableStateOf(true) }
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()

    LaunchedEffect(Unit) {
        while (true) {
            downloads = records()
            delay(1000)
        }
    }

    if (showSafetyNote) {
        AlertDialog(
            onDismissRequest = { showSafetyNote = false },
            title = { Text("Install only trusted APKs") },
            text = {
                Text("APK files can contain harmful software. Download and install files only from sources you trust.")
            },
            confirmButton = {
                Button(onClick = { showSafetyNote = false }) {
                    Text("Understood")
                }
            }
        )
    }

    Scaffold(
        topBar = { TopAppBar(title = { Text("APK Downloader") }) },
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Text(
                "Download APK files from direct HTTPS links.",
                style = MaterialTheme.typography.bodyMedium
            )
            OutlinedTextField(
                value = url,
                onValueChange = { url = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("APK download URL") },
                placeholder = { Text("https://example.com/app.apk") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri)
            )
            Button(
                onClick = {
                    val error = onDownload(url)
                    scope.launch {
                        snackbarHostState.showSnackbar(error ?: "Download added")
                    }
                    if (error == null) url = ""
                },
                modifier = Modifier.fillMaxWidth(),
                enabled = url.isNotBlank()
            ) {
                Icon(Icons.Default.Download, contentDescription = null)
                Spacer(Modifier.width(4.dp))
                Text("Download APK")
            }
            Spacer(Modifier.height(4.dp))
            Text("Downloads", style = MaterialTheme.typography.titleLarge)

            if (downloads.isEmpty()) {
                Text(
                    "Your APK downloads will appear here.",
                    style = MaterialTheme.typography.bodyMedium
                )
            } else {
                LazyColumn(
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxSize()
                ) {
                    items(downloads, key = { it.id }) { item ->
                        DownloadCard(
                            item = item,
                            onInstall = {
                                val error = onInstall(item.id)
                                if (error != null) {
                                    scope.launch { snackbarHostState.showSnackbar(error) }
                                }
                            },
                            onRemove = { onRemove(item.id) }
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun DownloadCard(
    item: DownloadRecord,
    onInstall: () -> Unit,
    onRemove: () -> Unit
) {
    val isComplete = item.status == DownloadManager.STATUS_SUCCESSFUL
    val isActive = item.status == DownloadManager.STATUS_RUNNING ||
        item.status == DownloadManager.STATUS_PENDING ||
        item.status == DownloadManager.STATUS_PAUSED

    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(item.title, style = MaterialTheme.typography.titleMedium)
                    Text(downloadStatus(item), style = MaterialTheme.typography.bodySmall)
                }
                if (isComplete) {
                    IconButton(onClick = onInstall) {
                        Icon(Icons.Default.InstallMobile, contentDescription = "Install APK")
                    }
                }
                IconButton(onClick = onRemove) {
                    Icon(Icons.Default.Delete, contentDescription = "Remove download")
                }
            }
            if (isActive) {
                if (item.totalBytes > 0) {
                    LinearProgressIndicator(
                        progress = {
                            (item.downloadedBytes.toFloat() / item.totalBytes).coerceIn(0f, 1f)
                        },
                        modifier = Modifier.fillMaxWidth()
                    )
                    Text(
                        "${formatBytes(item.downloadedBytes)} of ${formatBytes(item.totalBytes)}",
                        style = MaterialTheme.typography.bodySmall
                    )
                } else {
                    LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
                }
            } else if (item.status == DownloadManager.STATUS_FAILED) {
                Text("Download failed (code ${item.reason}).", color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

private fun downloadStatus(item: DownloadRecord): String = when (item.status) {
    DownloadManager.STATUS_PENDING -> "Waiting to download"
    DownloadManager.STATUS_RUNNING -> "Downloading"
    DownloadManager.STATUS_PAUSED -> "Paused"
    DownloadManager.STATUS_SUCCESSFUL -> "Ready to install"
    DownloadManager.STATUS_FAILED -> "Download failed"
    else -> "Checking download"
}

private fun formatBytes(bytes: Long): String {
    if (bytes < 1024) return "$bytes B"
    val kilobytes = bytes / 1024.0
    if (kilobytes < 1024) return "%.1f KB".format(kilobytes)
    return "%.1f MB".format(kilobytes / 1024)
}
