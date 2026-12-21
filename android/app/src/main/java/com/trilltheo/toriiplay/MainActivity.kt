package com.trilltheo.toriiplay

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.trilltheo.toriiplay.data.LocalStore
import com.trilltheo.toriiplay.ui.ToriiApp
import com.trilltheo.toriiplay.ui.ToriiTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = LocalStore(applicationContext)
        setContent {
            ToriiTheme {
                ToriiApp(store = store)
            }
        }
    }
}
