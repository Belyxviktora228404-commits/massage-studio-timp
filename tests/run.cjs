const fs = require("node:fs");
const newman = require("newman");
const collection = require("./studio.postman_collection.json");
const settings = JSON.parse(fs.readFileSync(0, "utf8"));
const envVar = Object.entries(settings).map(([key, value]) => ({key, value}));

newman.run({collection, envVar, ignoreRedirects: true, timeoutRequest: 10000}, (error, summary) => {
    if (error) throw error;
    const {executions, failures, stats} = summary.run;
    const rows = executions.map((entry, i) => {
        const checks = entry.assertions || [];
        const ok = checks.length && checks.every(a => !a.error);
        return `| ${i+1} | ${entry.item.name} | ${entry.request.method} /${entry.request.url.path.join("/")} | ${checks.map(a => a.assertion).join(", ")} | ${entry.response?.code || "—"} | ${ok ? "Пройден" : "Ошибка"} |`;
    });
    const output = [
        "# Проверка коллекции Postman",
        "",
        `Newman ${require("newman/package.json").version}, Node.js ${process.version}. ${new Date().toISOString()}.`,
        `Выполнено запросов — ${rows.length}, проверок — ${stats.assertions.total}, ошибок — ${failures.length}.`,
        "",
        "Отдельная схема с демоданными. Локальный HTTP без автоматических переходов. [Коллекция](studio.postman_collection.json).",
        "",
        "| № | Сценарий | Запрос | Ожидание | Получено | Итог |",
        "|---|---|---|---|---|---|",
        ...rows, ""
    ].join("\n");
    console.log(output);
    if (failures.length || rows.length !== collection.item.length || rows.some(row => row.endsWith("Ошибка |"))) {
        process.exitCode = 1;
    } else {
        fs.writeFileSync("newman.md", output);
    }
});
