plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "fr.balaiduckman.portier"
    compileSdk = 35

    defaultConfig {
        applicationId = "fr.balaiduckman.portier"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
    }

    signingConfigs {
        // Clé partagée et publique (mot de passe « android ») : toutes les builds, locales
        // ou GitHub Actions, ont la même signature, donc une nouvelle version s'installe
        // par-dessus l'ancienne. Ce n'est pas une clé de publication Play Store.
        create("portier") {
            storeFile = file("portier-debug.keystore")
            storePassword = "android"
            keyAlias = "portier"
            keyPassword = "android"
        }
    }

    buildTypes {
        debug {
            signingConfig = signingConfigs.getByName("portier")
        }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("portier")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.documentfile:documentfile:1.0.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")

    testImplementation("junit:junit:4.13.2")
    // Dans les tests JVM, org.json d'Android n'est qu'un bouchon : on utilise la vraie bibliothèque.
    testImplementation("org.json:json:20240303")
}
