package com.wechatbot.app

import android.net.Uri
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.launch

/** Where to find the address and the access code (the ready-made APK has neither built in). */
const val CONNECT_HINT = "地址是 https://<机器名>.<Tailnet DNS name>，比如 https://wechat-bot.tail1234.ts.net；" +
    "口令是机器人文件夹里 .env 文件中 APP_TOKEN= 后面那串字符。" +
    "也可以把整条登录链接（https://…/#token=…）粘贴到地址栏，口令会自动填好。"

data class Connection(val server: String, val token: String)

/** What the user typed or pasted. A login link (https://host/#token=…) fills in both.
 *  Throws ApiException saying what is missing or wrong. */
fun parseConnection(serverInput: String, tokenInput: String): Connection {
    var server = serverInput.trim()
    var token = tokenInput.trim()
    val i = server.indexOf("#token=")
    if (i >= 0) {
        token = Uri.decode(server.substring(i + "#token=".length).substringBefore('&')).trim()
        server = server.substring(0, i)
    }
    server = server.trim().trimEnd('/')
    if (server.isEmpty()) throw ApiException("填一下服务器地址")
    if (!server.contains("://")) server = "https://$server"
    if (server.startsWith("http://") && !BuildConfig.ALLOW_CLEARTEXT)
        throw ApiException("APP 只能连 https 开头的地址（Tailscale 的地址）。局域网里的 http 地址，请用浏览器打开网页版。")
    if (token.isEmpty()) throw ApiException("填一下访问口令")
    return Connection(server, token)
}

/** First start without a built-in connection: ask for it before anything else. */
@Composable
fun ConnectScreen(onDone: () -> Unit) {
    Scaffold(containerColor = MaterialTheme.colorScheme.background) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 24.dp),
        ) {
            Text("连接${botName()}", fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(12.dp))
            Text("第一次打开，要填机器人的地址和访问口令：", style = MaterialTheme.typography.bodyLarge)
            Spacer(Modifier.height(8.dp))
            for (line in listOf(
                "地址：https://<机器名>.<Tailnet DNS name>，比如 https://wechat-bot.tail1234.ts.net。说明文档「部署」一页里有怎么查。",
                "口令：机器人文件夹里 .env 文件中 APP_TOKEN= 后面那串字符，用记事本打开 .env 就能看到。",
                "有登录链接（https://…/#token=…）的话，整条粘贴到地址栏就行，口令会自动填好。",
                "手机上要先打开 Tailscale，登录和机器人同一个账号。",
            )) Muted("· $line", Modifier.padding(vertical = 3.dp))
            Spacer(Modifier.height(16.dp))
            Panel(padding = 16.dp) { ConnectionForm(firstRun = true, onSaved = onDone) }
        }
    }
}

/** Address + access code. On first start it checks the connection before going on. */
@Composable
fun ConnectionForm(firstRun: Boolean, onSaved: () -> Unit) {
    val app = LocalApp.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    var server by remember { mutableStateOf(app.prefs.server) }
    var token by remember { mutableStateOf(app.prefs.token) }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }

    fun save() {
        val c = try {
            parseConnection(server, token)
        } catch (e: ApiException) {
            error = e.message
            return
        }
        server = c.server
        token = c.token
        app.prefs.server = c.server
        app.prefs.token = c.token
        if (!firstRun) {
            app.say("已保存，正在连接…")
            onSaved()
            return
        }
        busy = true
        error = null
        scope.launch {
            try {
                app.api.get("status")
                app.say("已连接")
                onSaved()
            } catch (e: Exception) {
                error = e.message ?: "连不上"
            } finally {
                busy = false
            }
        }
    }

    Column {
        OutlinedTextField(server, { server = it; error = null }, singleLine = true,
            label = { Text("服务器地址（或整条登录链接）") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(token, { token = it; error = null }, singleLine = true, label = { Text("访问口令") },
            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth().padding(top = 6.dp))
        error?.let {
            Text(it, color = MaterialTheme.colorScheme.error, fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp))
        }
        Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            FilledTonalButton(onClick = { save() }, enabled = !busy) { Text(if (busy) "正在连接…" else "保存并连接") }
            Spacer(Modifier.width(8.dp))
            TextButton(onClick = {
                val text = clipboard.getText()?.text?.trim().orEmpty()
                if (text.isEmpty()) app.say("剪贴板里没有文字") else {
                    server = text
                    error = null
                    if ("#token=" in text) runCatching { parseConnection(text, "") }.onSuccess {
                        server = it.server
                        token = it.token
                    }
                }
            }) { Text("粘贴登录链接") }
        }
        if (!firstRun && Prefs.DEFAULT_SERVER.isNotBlank()) {
            TextButton(onClick = {
                app.prefs.reset()
                server = app.prefs.server
                token = app.prefs.token
                app.say("已恢复内置的连接设置")
                onSaved()
            }) { Text("恢复内置设置") }
        }
    }
}
