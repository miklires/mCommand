plugins {
    java
    id("com.gradleup.shadow") version "9.0.0"
    id("com.modrinth.minotaur") version "2.9.0"
}

group = "io.github.miklires"
version = "1.1.2-paper26.4.1-beta.1"

java {
    toolchain.languageVersion.set(JavaLanguageVersion.of(25))
}

repositories {
    mavenCentral()
    maven("https://repo.papermc.io/repository/maven-public/")
}

dependencies {
    compileOnly("io.papermc.paper:paper-api:26.4.1.build.74-alpha")
    implementation("org.bstats:bstats-bukkit:3.1.0")

    testImplementation(platform("org.junit:junit-bom:5.11.4"))
    testImplementation("org.junit.jupiter:junit-jupiter")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
    testRuntimeOnly("io.papermc.paper:paper-api:26.4.1.build.74-alpha")
}

tasks {
    jar { archiveClassifier.set("plain") }

    shadowJar {
        archiveClassifier.set("")
        archiveFileName.set("mCommand-${project.version}.jar")
        relocate("org.bstats", "io.github.miklires.mcommand.libs.bstats")
    }
    build { dependsOn(shadowJar) }
    processResources {
        inputs.property("pluginVersion", project.version.toString())
        filesMatching("plugin.yml") {
            expand("version" to project.version)
        }
    }
    test { useJUnitPlatform() }
}

modrinth {
    token.set(System.getenv("MODRINTH_TOKEN") ?: "")
    projectId.set(System.getenv("MODRINTH_PROJECT_ID") ?: "")
    versionNumber.set(project.version.toString())
    versionName.set("mCommand ${project.version}")
    versionType.set("release")
    uploadFile.set(tasks.shadowJar)
    gameVersions.add("26.3")
    loaders.addAll("paper", "purpur", "folia")
    changelog.set(provider { file("CHANGELOG.md").readText() })
    syncBodyFrom.set(file("README.md").readText())
}
