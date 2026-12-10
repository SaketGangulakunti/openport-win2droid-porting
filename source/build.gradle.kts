plugins {
    id("com.android.application")
}

android {
    namespace = "app.openport.browser"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.openport.browser"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_1_8
        targetCompatibility = JavaVersion.VERSION_1_8
    }
}
