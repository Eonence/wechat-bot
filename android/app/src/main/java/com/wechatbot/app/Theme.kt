package com.wechatbot.app

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

// Warm rose palette.
val Rose = Color(0xFFD45D79)
val RoseDark = Color(0xFFB0435F)
val RoseSoft = Color(0xFFFBE3E8)
val Peach = Color(0xFFF6B48F)
val PeachSoft = Color(0xFFFFEBDD)
val Cream = Color(0xFFFFF8F6)
val Ink = Color(0xFF2E2427)
val InkSoft = Color(0xFF7B6A6F)
val Line = Color(0xFFF0E3E5)
val Mint = Color(0xFF3FA796)
val MintSoft = Color(0xFFDDF2EE)

private val Colors = lightColorScheme(
    primary = Rose,
    onPrimary = Color.White,
    primaryContainer = RoseSoft,
    onPrimaryContainer = Color(0xFF5E1A2C),
    secondary = Peach,
    onSecondary = Ink,
    secondaryContainer = PeachSoft,
    onSecondaryContainer = Color(0xFF5A2F14),
    tertiary = Mint,
    tertiaryContainer = MintSoft,
    onTertiaryContainer = Color(0xFF0E4A40),
    background = Cream,
    onBackground = Ink,
    surface = Cream,
    onSurface = Ink,
    surfaceVariant = Color(0xFFF7ECEE),
    onSurfaceVariant = InkSoft,
    surfaceContainerLowest = Color.White,
    surfaceContainerLow = Color(0xFFFFFBFA),
    surfaceContainer = Color(0xFFFCF1F2),
    surfaceContainerHigh = Color(0xFFF9EBED),
    surfaceContainerHighest = Color(0xFFF5E4E7),
    outline = Color(0xFFD9C4C8),
    outlineVariant = Line,
    error = Color(0xFFC62828),
)

private val AppShapes = Shapes(
    extraSmall = RoundedCornerShape(6.dp),
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(22.dp),
    extraLarge = RoundedCornerShape(28.dp),
)

@Composable
fun BotTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = Colors, shapes = AppShapes, content = content)
}

/** A stable soft colour per name, for the letter avatars. */
fun avatarColor(name: String): Pair<Color, Color> {
    val palette = listOf(
        Color(0xFFFBE3E8) to Color(0xFFB0435F),
        Color(0xFFFFEBDD) to Color(0xFFB2592A),
        Color(0xFFDDF2EE) to Color(0xFF237A6B),
        Color(0xFFE5E9FB) to Color(0xFF4A57A8),
        Color(0xFFF3E6FA) to Color(0xFF8146A3),
        Color(0xFFFFF4CC) to Color(0xFF8A6D00),
    )
    return palette[(name.hashCode() and 0x7fffffff) % palette.size]
}
