# Use the same Python as OPALX so geometry tests cannot silently skip PyVista.
file(READ "${resources}/python-dependencies.json" manifest)
string(JSON python GET "${manifest}" geometry path)
cmake_path(ABSOLUTE_PATH python BASE_DIRECTORY "${resources}" NORMALIZE)
execute_process(COMMAND "${python}" -I -B "${CMAKE_CURRENT_LIST_DIR}/TestPresets.py"
                COMMAND_ERROR_IS_FATAL ANY)
