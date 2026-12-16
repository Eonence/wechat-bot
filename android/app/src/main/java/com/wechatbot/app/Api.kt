package com.wechatbot.app

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** Connection settings. Defaults come from the build (BuildConfig), so a freshly installed
 *  app connects right away; values changed in 设置 override them on this phone. */
class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("connection", Context.MODE_PRIVATE)
    var server: String
        get() = sp.getString("server", null) ?: DEFAULT_SERVER
        set(v) = sp.edit().putString("server", v.trim().trimEnd('/')).apply()
    var token: String
        get() = sp.getString("token", null) ?: BuildConfig.APP_TOKEN
        set(v) = sp.edit().putString("token", v.trim()).apply()

    /** Forget phone-side changes and use the built-in connection again. */
    fun reset() = sp.edit().remove("server").remove("token").apply()

    companion object {
        val DEFAULT_SERVER: String =
            BuildConfig.SERVER_URL.trimEnd('/')
    }
}

class ApiException(message: String) : Exception(message)

/** Talks to the brain's JSON API (brain/appapi.py) over Tailscale. */
class Api(private val prefs: Prefs) {

    suspend fun get(path: String): JSONObject = request("GET", path, null)
    suspend fun post(path: String, body: JSONObject = JSONObject()): JSONObject = request("POST", path, body)
    suspend fun put(path: String, body: JSONObject): JSONObject = request("PUT", path, body)
    suspend fun delete(path: String): JSONObject = request("DELETE", path, null)

    private suspend fun request(method: String, path: String, body: JSONObject?): JSONObject =
        withContext(Dispatchers.IO) {
            if (prefs.server.isBlank()) throw ApiException("还没设置服务器地址，去「设置 → 手动修改连接」里填一下")
            if (prefs.token.isBlank()) throw ApiException("还没填访问口令，去「设置 → 手动修改连接」里填一下")
            val conn = try {
                URL(prefs.server + "/api/" + path).openConnection() as HttpURLConnection
            } catch (e: Exception) {
                throw ApiException("服务器地址不对：${prefs.server}")
            }
            try {
                conn.requestMethod = method
                conn.connectTimeout = 10_000
                conn.readTimeout = 90_000
                conn.setRequestProperty("Authorization", "Bearer ${prefs.token}")
                conn.setRequestProperty("Accept", "application/json")
                if (body != null) {
                    conn.doOutput = true
                    conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                    conn.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
                }
                val code = conn.responseCode
                val stream = if (code in 200..299) conn.inputStream else (conn.errorStream ?: conn.inputStream)
                val text = stream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                val json = if (text.isBlank()) JSONObject() else JSONObject(text)
                if (code !in 200..299) throw ApiException(json.optString("error", "HTTP $code"))
                json
            } catch (e: ApiException) {
                throw e
            } catch (e: java.io.IOException) {
                throw ApiException("连不上服务器（Tailscale 开着吗？）：${e.message}")
            } finally {
                conn.disconnect()
            }
        }

    companion object {
        fun enc(s: String): String = URLEncoder.encode(s, "UTF-8").replace("+", "%20")
    }
}

// ---------------------------------------------------------------- models

data class Reminder(
    val id: Int, val kind: String, val chat: String, val isGroup: Boolean, val mention: String,
    val content: String, val time: String, val display: String, val repeat: String, val repeatText: String,
    val status: String, val sent: String,
) {
    val isTask: Boolean get() = kind == "task"
    val target: String get() = if (isGroup) "$chat · @$mention" else chat

    companion object {
        fun from(o: JSONObject) = Reminder(
            o.optInt("id"), o.optString("kind", "remind"), o.optString("chat"), o.optBoolean("isGroup"),
            o.optString("mention"), o.optString("content"), o.optString("time"), o.optString("display"),
            o.optString("repeat", "none"), o.optString("repeatText"), o.optString("status"), o.optString("sent"),
        )
    }
}

/** Someone (or a group) the bot can send to: from 通讯录 and the chat history. */
data class Contact(
    val name: String, val isGroup: Boolean, val relation: String, val isOwner: Boolean,
    val recent: String, val self: Boolean,
) {
    companion object {
        fun from(o: JSONObject) = Contact(
            o.optString("name"), o.optBoolean("isGroup"), o.optString("relation"), o.optBoolean("isOwner"),
            o.optString("recent"), o.optBoolean("self"),
        )
    }
}

data class Owner(val wxid: String, val name: String, val chat: String, val admin: Boolean) {
    companion object {
        fun from(o: JSONObject) = Owner(o.optString("wxid"), o.optString("name"), o.optString("chat"),
            o.optBoolean("admin"))
    }
}

data class Memo(
    val id: Int, val person: String, val content: String, val saved: String,
    val chat: String, val isGroup: Boolean,   // where it was written ("" for memos added in the app)
) {
    companion object {
        fun from(o: JSONObject) = Memo(o.optInt("id"), o.optString("person"), o.optString("content"), o.optString("saved"),
            o.optString("chat"), o.optBoolean("isGroup"))
    }
}

data class ChatSummary(
    val key: String, val title: String, val isGroup: Boolean,
    val lastText: String, val lastTime: String, val lastSender: String, val lastRole: String,
) {
    companion object {
        fun from(o: JSONObject): ChatSummary {
            val last = o.optJSONObject("last") ?: JSONObject()
            return ChatSummary(
                o.optString("key"), o.optString("title"), o.optBoolean("isGroup"),
                last.optString("text"), last.optString("time"), last.optString("sender"), last.optString("role"),
            )
        }
    }
}

data class ChatMessage(
    val index: Int, val role: String, val sender: String, val relation: String, val owner: Boolean,
    val type: String, val text: String, val time: String, val actions: List<String>,
) {
    companion object {
        fun from(o: JSONObject) = ChatMessage(
            o.optInt("index"), o.optString("role"), o.optString("sender"), o.optString("relation"),
            o.optBoolean("owner"), o.optString("type", "text"), o.optString("text"), o.optString("time"),
            o.optJSONArray("actions").strings(),
        )
    }
}

data class Person(
    val key: String, val name: String, val wxid: String, val chats: List<String>, val relation: String,
    val notes: String, val isOwner: Boolean, val facts: List<String>, val lastSeen: String,
) {
    companion object {
        fun from(o: JSONObject) = Person(
            o.optString("key"), o.optString("name"), o.optString("wxid"), o.optJSONArray("chats").strings(),
            o.optString("relation"), o.optString("notes"), o.optBoolean("isOwner"),
            o.optJSONArray("facts").strings(), o.optString("lastSeen"),
        )
    }
}

fun JSONArray?.strings(): List<String> =
    if (this == null) emptyList() else (0 until length()).map { optString(it) }

fun <T> JSONArray?.mapObjects(f: (JSONObject) -> T): List<T> =
    if (this == null) emptyList() else (0 until length()).mapNotNull { optJSONObject(it)?.let(f) }
