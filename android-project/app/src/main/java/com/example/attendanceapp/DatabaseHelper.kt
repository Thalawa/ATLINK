package com.example.attendanceapp

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import org.json.JSONArray
import org.json.JSONObject

class DatabaseHelper(context: Context) : SQLiteOpenHelper(context, DATABASE_NAME, null, DATABASE_VERSION) {

    companion object {
        private const val DATABASE_NAME = "attendance.db"
        private const val DATABASE_VERSION = 1

        // Tables
        private const val TABLE_STUDENTS = "students"
        private const val TABLE_ATTENDANCE = "attendance"
        private const val TABLE_SETTINGS = "settings"

        // Common Column
        private const val COLUMN_ID = "id"

        // Students Table Columns
        private const val COLUMN_RANK = "rank"
        private const val COLUMN_NAME = "name"
        private const val COLUMN_COUNTRY = "country"
        private const val COLUMN_GROUP_NAME = "group_name"
        private const val COLUMN_MANUAL_DEDUCTION = "manual_deduction"
        private const val COLUMN_CREATED_AT = "created_at"

        // Attendance Table Columns
        private const val COLUMN_STUDENT_ID = "student_id"
        private const val COLUMN_DATE = "date"
        private const val COLUMN_STATUS = "status"

        // Settings Table Columns
        private const val COLUMN_KEY = "key"
        private const val COLUMN_VALUE = "value"
    }

    override fun onCreate(db: SQLiteDatabase) {
        val createStudentsTable = ("CREATE TABLE " + TABLE_STUDENTS + "("
                + COLUMN_ID + " INTEGER PRIMARY KEY AUTOINCREMENT,"
                + COLUMN_RANK + " TEXT NOT NULL,"
                + COLUMN_NAME + " TEXT NOT NULL,"
                + COLUMN_COUNTRY + " TEXT NOT NULL,"
                + COLUMN_GROUP_NAME + " TEXT NOT NULL,"
                + COLUMN_MANUAL_DEDUCTION + " REAL DEFAULT 0.0,"
                + COLUMN_CREATED_AT + " DATETIME DEFAULT CURRENT_TIMESTAMP" + ")")
        db.execSQL(createStudentsTable)

        val createAttendanceTable = ("CREATE TABLE " + TABLE_ATTENDANCE + "("
                + COLUMN_ID + " INTEGER PRIMARY KEY AUTOINCREMENT,"
                + COLUMN_STUDENT_ID + " INTEGER NOT NULL,"
                + COLUMN_DATE + " TEXT NOT NULL,"
                + COLUMN_STATUS + " TEXT NOT NULL,"
                + "UNIQUE(" + COLUMN_STUDENT_ID + ", " + COLUMN_DATE + ") ON CONFLICT REPLACE,"
                + "FOREIGN KEY(" + COLUMN_STUDENT_ID + ") REFERENCES " + TABLE_STUDENTS + "(" + COLUMN_ID + ") ON DELETE CASCADE" + ")")
        db.execSQL(createAttendanceTable)

        val createSettingsTable = ("CREATE TABLE " + TABLE_SETTINGS + "("
                + COLUMN_ID + " INTEGER PRIMARY KEY AUTOINCREMENT,"
                + COLUMN_KEY + " TEXT UNIQUE NOT NULL,"
                + COLUMN_VALUE + " TEXT NOT NULL" + ")")
        db.execSQL(createSettingsTable)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        db.execSQL("DROP TABLE IF EXISTS $TABLE_SETTINGS")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_ATTENDANCE")
        db.execSQL("DROP TABLE IF EXISTS $TABLE_STUDENTS")
        onCreate(db)
    }

    override fun onConfigure(db: SQLiteDatabase) {
        super.onConfigure(db)
        db.setForeignKeyConstraintsEnabled(true)
    }

    // --- Settings Helper Functions ---
    fun getSettingsJson(): String {
        val db = this.readableDatabase
        val cursor = db.query(TABLE_SETTINGS, arrayOf(COLUMN_VALUE), "$COLUMN_KEY = ?", arrayOf("statuses"), null, null, null)
        var result = "{}"
        if (cursor.moveToFirst()) {
            result = cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_VALUE))
        }
        cursor.close()
        return result
    }

    fun saveSettingsJson(json: String) {
        val db = this.writableDatabase
        val values = ContentValues().apply {
            put(COLUMN_KEY, "statuses")
            put(COLUMN_VALUE, json)
        }
        db.insertWithOnConflict(TABLE_SETTINGS, null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    // --- Students Helper Functions ---
    fun getStudentsJson(): String {
        val db = this.readableDatabase
        val studentsList = JSONArray()
        
        // Load custom statuses configuration to compute total deductions in Kotlin
        val statusesString = getSettingsJson()
        val statusesConfig = try {
            JSONObject(statusesString)
        } catch (e: Exception) {
            JSONObject()
        }

        val cursor = db.rawQuery("SELECT * FROM $TABLE_STUDENTS", null)
        if (cursor.moveToFirst()) {
            do {
                val studentId = cursor.getInt(cursor.getColumnIndexOrThrow(COLUMN_ID))
                val rank = cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_RANK))
                val name = cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_NAME))
                val country = cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_COUNTRY))
                val groupName = cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_GROUP_NAME))
                val manualDeduction = cursor.getDouble(cursor.getColumnIndexOrThrow(COLUMN_MANUAL_DEDUCTION))

                // Calculate deductions for student
                var totalDeductions = manualDeduction
                val attCursor = db.query(TABLE_ATTENDANCE, arrayOf(COLUMN_STATUS), "$COLUMN_STUDENT_ID = ?", arrayOf(studentId.toString()), null, null, null)
                if (attCursor.moveToFirst()) {
                    do {
                        val status = attCursor.getString(attCursor.getColumnIndexOrThrow(COLUMN_STATUS))
                        val statusInfo = statusesConfig.optJSONObject(status)
                        val weight = statusInfo?.optDouble("weight") ?: if (status == "present") 0.0 else when(status) {
                            "absent" -> 4.0
                            "medical" -> 1.0
                            "excused" -> 2.0
                            "late" -> 0.5
                            else -> 0.0
                        }
                        totalDeductions += weight
                    } while (attCursor.moveToNext())
                }
                attCursor.close()

                val studentObj = JSONObject().apply {
                    put("id", studentId)
                    put("rank", rank)
                    put("name", name)
                    put("country", country)
                    put("group_name", groupName)
                    put("manual_deduction", manualDeduction)
                    put("total_deductions", Math.round(totalDeductions * 100.0) / 100.0)
                    put("total_score", Math.max(0.0, Math.round((100.0 - totalDeductions) * 100.0) / 100.0))
                }
                studentsList.put(studentObj)
            } while (cursor.moveToNext())
        }
        cursor.close()
        return studentsList.toString()
    }

    fun addStudent(json: String): String {
        val db = this.writableDatabase
        val obj = JSONObject(json)
        val values = ContentValues().apply {
            put(COLUMN_RANK, obj.getString("rank"))
            put(COLUMN_NAME, obj.getString("name"))
            put(COLUMN_COUNTRY, obj.getString("country"))
            put(COLUMN_GROUP_NAME, obj.getString("group_name"))
            put(COLUMN_MANUAL_DEDUCTION, 0.0)
        }
        val id = db.insert(TABLE_STUDENTS, null, values)
        
        val result = JSONObject().apply {
            put("id", id)
            put("message", "Student added successfully")
        }
        return result.toString()
    }

    fun deleteStudent(id: Int) {
        val db = this.writableDatabase
        db.delete(TABLE_STUDENTS, "$COLUMN_ID = ?", arrayOf(id.toString()))
    }

    fun updateManualDeduction(id: Int, deduction: Double) {
        val db = this.writableDatabase
        val values = ContentValues().apply {
            put(COLUMN_MANUAL_DEDUCTION, deduction)
        }
        db.update(TABLE_STUDENTS, values, "$COLUMN_ID = ?", arrayOf(id.toString()))
    }

    // --- Attendance Helper Functions ---
    fun getAttendanceJson(date: String): String {
        val db = this.readableDatabase
        val list = JSONArray()
        val query = if (date.isEmpty()) {
            "SELECT * FROM $TABLE_ATTENDANCE"
        } else {
            "SELECT * FROM $TABLE_ATTENDANCE WHERE $COLUMN_DATE = ?"
        }
        val args = if (date.isEmpty()) null else arrayOf(date)
        val cursor = db.rawQuery(query, args)
        if (cursor.moveToFirst()) {
            do {
                val attObj = JSONObject().apply {
                    put("id", cursor.getInt(cursor.getColumnIndexOrThrow(COLUMN_ID)))
                    put("student_id", cursor.getInt(cursor.getColumnIndexOrThrow(COLUMN_STUDENT_ID)))
                    put("date", cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_DATE)))
                    put("status", cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_STATUS)))
                }
                list.put(attObj)
            } while (cursor.moveToNext())
        }
        cursor.close()
        return list.toString()
    }

    fun getAttendanceRangeJson(start: String, end: String): String {
        val db = this.readableDatabase
        val list = JSONArray()
        val cursor = db.query(TABLE_ATTENDANCE, null, "$COLUMN_DATE >= ? AND $COLUMN_DATE <= ?", arrayOf(start, end), null, null, null)
        if (cursor.moveToFirst()) {
            do {
                val attObj = JSONObject().apply {
                    put("id", cursor.getInt(cursor.getColumnIndexOrThrow(COLUMN_ID)))
                    put("student_id", cursor.getInt(cursor.getColumnIndexOrThrow(COLUMN_STUDENT_ID)))
                    put("date", cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_DATE)))
                    put("status", cursor.getString(cursor.getColumnIndexOrThrow(COLUMN_STATUS)))
                }
                list.put(attObj)
            } while (cursor.moveToNext())
        }
        cursor.close()
        return list.toString()
    }

    fun saveAttendance(json: String) {
        val db = this.writableDatabase
        val obj = JSONObject(json)
        val studentId = obj.getInt("student_id")
        val date = obj.getString("date")
        val status = obj.getString("status")

        val values = ContentValues().apply {
            put(COLUMN_STUDENT_ID, studentId)
            put(COLUMN_DATE, date)
            put(COLUMN_STATUS, status)
        }
        db.insertWithOnConflict(TABLE_ATTENDANCE, null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }

    // --- Helper Functions for Excel Import ---
    fun findOrCreateStudent(rank: String, name: String, country: String, groupName: String): Long {
        val db = this.writableDatabase
        val cursor = db.query(TABLE_STUDENTS, arrayOf(COLUMN_ID), "$COLUMN_NAME = ? AND $COLUMN_GROUP_NAME = ?", arrayOf(name, groupName), null, null, null)
        if (cursor.moveToFirst()) {
            val id = cursor.getLong(cursor.getColumnIndexOrThrow(COLUMN_ID))
            cursor.close()
            
            // Optionally update rank and country if they exist
            val values = ContentValues().apply {
                put(COLUMN_RANK, rank)
                put(COLUMN_COUNTRY, country)
            }
            db.update(TABLE_STUDENTS, values, "$COLUMN_ID = ?", arrayOf(id.toString()))
            return id
        }
        cursor.close()

        val values = ContentValues().apply {
            put(COLUMN_RANK, rank)
            put(COLUMN_NAME, name)
            put(COLUMN_COUNTRY, country)
            put(COLUMN_GROUP_NAME, groupName)
            put(COLUMN_MANUAL_DEDUCTION, 0.0)
        }
        return db.insert(TABLE_STUDENTS, null, values)
    }

    fun saveAttendanceRecord(studentId: Long, date: String, status: String) {
        val db = this.writableDatabase
        val values = ContentValues().apply {
            put(COLUMN_STUDENT_ID, studentId)
            put(COLUMN_DATE, date)
            put(COLUMN_STATUS, status)
        }
        db.insertWithOnConflict(TABLE_ATTENDANCE, null, values, SQLiteDatabase.CONFLICT_REPLACE)
    }
}
