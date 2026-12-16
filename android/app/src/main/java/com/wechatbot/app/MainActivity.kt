@file:OptIn(ExperimentalMaterial3Api::class)

package com.wechatbot.app

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Create
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContent { BotApp() }
    }
}

enum class Tab(val title: String, val icon: ImageVector) {
    Reminders("提醒", Icons.Filled.Notifications),
    Memos("备忘", Icons.Filled.Create),
    Chats("对话", Icons.AutoMirrored.Filled.List),
    People("联系人", Icons.Filled.Person),
    Settings("设置", Icons.Filled.Settings),
}

/** Pages opened on top of the tabs. */
sealed interface Route {
    data class EditReminder(val reminder: Reminder?, val preset: ReminderPreset? = null) : Route
    data class ChatLog(val key: String, val title: String, val isGroup: Boolean) : Route
    data class EditPerson(val person: Person) : Route
}

/** App-wide state: the API, page stack, snackbar, and "data changed" counters. */
class AppState(
    val api: Api, val prefs: Prefs, val snackbar: SnackbarHostState, private val scope: CoroutineScope,
    /** What the bot is called in the UI (res/values/strings.xml bot_name; override it in android/custom). */
    val bot: String,
) {
    var tab by mutableStateOf(Tab.Reminders)
    val stack = mutableStateListOf<Route>()
    var remindersVersion by mutableIntStateOf(0)
    var peopleVersion by mutableIntStateOf(0)
    var picker by mutableStateOf<PickRequest?>(null)

    fun pickContact(title: String, kind: PickKind = PickKind.Any, onPick: (Contact) -> Unit) {
        picker = PickRequest(title, kind, onPick)
    }

    fun open(route: Route) = stack.add(route)
    fun back() {
        if (stack.isNotEmpty()) stack.removeAt(stack.lastIndex)
    }

    fun say(msg: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(msg)
        }
    }

    /** Run an API call; errors become a snackbar. */
    fun run(block: suspend () -> Unit) {
        scope.launch {
            try {
                block()
            } catch (e: Exception) {
                say(e.message ?: "出错了")
            }
        }
    }
}

val LocalApp = staticCompositionLocalOf<AppState> { error("AppState not provided") }

@Composable
fun BotApp() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val app = remember {
        val prefs = Prefs(context)
        AppState(Api(prefs), prefs, SnackbarHostState(), scope, context.getString(R.string.bot_name))
    }
    BotTheme {
        CompositionLocalProvider(LocalApp provides app) {
            BackHandler(enabled = app.stack.isNotEmpty() || app.picker != null) {
                if (app.picker != null) app.picker = null else app.back()
            }
            // The ready-made APK has no built-in connection: ask for it first.
            var connected by remember { mutableStateOf(app.prefs.server.isNotBlank() && app.prefs.token.isNotBlank()) }
            Box(Modifier.fillMaxSize()) {
                if (!connected) ConnectScreen { connected = true } else HomeScreen(app)
                app.stack.lastOrNull()?.let { route ->
                    FullScreenBox {
                        when (route) {
                            is Route.EditReminder -> ReminderEditor(route.reminder, route.preset)
                            is Route.ChatLog -> ChatLogScreen(route.key, route.title, route.isGroup)
                            is Route.EditPerson -> PersonEditor(route.person)
                        }
                    }
                }
                app.picker?.let { req ->
                    FullScreenBox {
                        ContactPicker(req.title, req.kind, onDismiss = { app.picker = null }) { c ->
                            app.picker = null
                            req.onPick(c)
                        }
                    }
                }
                SnackbarHost(
                    app.snackbar,
                    Modifier.align(Alignment.BottomCenter).navigationBarsPadding()
                        .padding(bottom = if (app.stack.isEmpty()) 150.dp else 12.dp),
                )
            }
        }
    }
}

@Composable
private fun HomeScreen(app: AppState) {
    Scaffold(
        contentWindowInsets = WindowInsets(0),
        bottomBar = {
            NavigationBar(containerColor = Color.White, tonalElevation = 0.dp) {
                Tab.entries.forEach { t ->
                    NavigationBarItem(
                        selected = t == app.tab,
                        onClick = { app.tab = t },
                        icon = { Icon(t.icon, contentDescription = t.title) },
                        label = { Text(t.title) },
                        colors = NavigationBarItemDefaults.colors(
                            selectedIconColor = RoseDark, selectedTextColor = RoseDark, indicatorColor = RoseSoft,
                        ),
                    )
                }
            }
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Box(Modifier.padding(padding)) {
            when (app.tab) {
                Tab.Reminders -> RemindersScreen()
                Tab.Memos -> MemosScreen()
                Tab.Chats -> ChatsScreen()
                Tab.People -> PeopleScreen()
                Tab.Settings -> SettingsScreen()
            }
        }
    }
}

/** Top bar for a tab (no back arrow) or a page (back arrow). */
@Composable
fun AppTopBar(title: String, subtitle: String? = null, back: Boolean = false,
              actions: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit = {}) {
    val app = LocalApp.current
    TopAppBar(
        title = {
            androidx.compose.foundation.layout.Column {
                Text(title, fontWeight = FontWeight.SemiBold, maxLines = 1)
                if (!subtitle.isNullOrBlank()) Muted(subtitle, maxLines = 1)
            }
        },
        navigationIcon = {
            if (back) IconButton(onClick = { app.back() }) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
            }
        },
        actions = actions,
        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
    )
}
