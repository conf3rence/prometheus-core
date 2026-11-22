def register(main_window):
    # Добавляем новую кнопку в меню "Справка"
    action = main_window.menuBar().addAction("🔌 Мой плагин")
    action.triggered.connect(lambda: main_window.con.append("[PLUGIN] Привет от плагина!"))