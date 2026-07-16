package com.example.attendanceapp

import android.app.Activity
import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import java.io.File
import java.io.FileOutputStream

class WebAppInterface(
    private val context: Context,
    private val dbHelper: DatabaseHelper,
    private val activity: Activity,
    private val webView: WebView
) {

    @JavascriptInterface
    fun getSettings(): String {
        return dbHelper.getSettingsJson()
    }

    @JavascriptInterface
    fun saveSettings(json: String) {
        dbHelper.saveSettingsJson(json)
    }

    @JavascriptInterface
    fun getStudents(): String {
        return dbHelper.getStudentsJson()
    }

    @JavascriptInterface
    fun addStudent(json: String): String {
        return dbHelper.addStudent(json)
    }

    @JavascriptInterface
    fun deleteStudent(id: Int) {
        dbHelper.deleteStudent(id)
    }

    @JavascriptInterface
    fun updateManualDeduction(id: Int, deduction: Float) {
        dbHelper.updateManualDeduction(id, deduction.toDouble())
    }

    @JavascriptInterface
    fun getAttendance(date: String): String {
        return dbHelper.getAttendanceJson(date)
    }

    @JavascriptInterface
    fun getAttendanceRange(start: String, end: String): String {
        return dbHelper.getAttendanceRangeJson(start, end)
    }

    @JavascriptInterface
    fun saveAttendance(json: String) {
        dbHelper.saveAttendance(json)
    }

    @JavascriptInterface
    fun findOrCreateStudent(rank: String, name: String, country: String, groupName: String): String {
        val id = dbHelper.findOrCreateStudent(rank, name, country, groupName)
        return id.toString()
    }

    @JavascriptInterface
    fun saveAttendanceRecord(studentId: Int, date: String, status: String) {
        dbHelper.saveAttendanceRecord(studentId.toLong(), date, status)
    }

    @JavascriptInterface
    fun saveExcelFile(base64Data: String, filename: String) {
        try {
            val fileBytes = Base64.decode(base64Data, Base64.DEFAULT)
            
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val resolver = context.contentResolver
                val contentValues = ContentValues().apply {
                    put(MediaStore.Downloads.DISPLAY_NAME, filename)
                    put(MediaStore.Downloads.MIME_TYPE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                    put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                }
                val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, contentValues)
                if (uri != null) {
                    resolver.openOutputStream(uri)?.use { outputStream ->
                        outputStream.write(fileBytes)
                    }
                    showToast("تم حفظ ملف Excel بنجاح في مجلد التنزيلات")
                } else {
                    showToast("خطأ أثناء إنشاء الملف في مجلد التنزيلات")
                }
            } else {
                val downloadsDir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                if (!downloadsDir.exists()) {
                    downloadsDir.mkdirs()
                }
                val file = File(downloadsDir, filename)
                FileOutputStream(file).use { fos ->
                    fos.write(fileBytes)
                }
                showToast("تم حفظ الملف في التنزيلات: ${file.absolutePath}")
            }
        } catch (e: Exception) {
            e.printStackTrace()
            showToast("خطأ أثناء حفظ الملف: ${e.message}")
        }
    }

    @JavascriptInterface
    fun exitApp() {
        activity.runOnUiThread {
            activity.finish()
        }
    }

    private fun showToast(message: String) {
        activity.runOnUiThread {
            Toast.makeText(context, message, Toast.LENGTH_LONG).show()
        }
    }
}
