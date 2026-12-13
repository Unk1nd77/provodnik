plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.detekt)
    application
}

repositories {
    mavenCentral()
}

dependencies {
    testImplementation(kotlin("test"))
}

kotlin {
    jvmToolchain(21)
}

detekt {
    buildUponDefaultConfig = true
}

application {
    mainClass = "shop.AppKt"
}

tasks.test {
    useJUnitPlatform()
}
