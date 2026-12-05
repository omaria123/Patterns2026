#!/usr/bin/env bash
set -e

BASE_URL="http://localhost:8080"

echo "1. Получение списка с рецептом до удаления номенклатуры "
curl -s -X POST "${BASE_URL}/api/filter/recipes" \
  -H "Content-Type: application/json" \
  -d "{}" | python3 -m json.tool --no-ensure-ascii

echo ""
echo "2. Поиск номенклатуры 'Базилик свежий' и получение ее ID "
NOM_JSON=$(curl -s -X POST "${BASE_URL}/api/filter/nomenclature" \
  -H "Content-Type: application/json" \
  -d '{"name": "Базилик свежий", "filter_type": "equals"}')
echo "${NOM_JSON}" | python3 -m json.tool --no-ensure-ascii

BASIL_ID=$(echo "${NOM_JSON}" | python3 -c "import sys, json; print(json.load(sys.stdin)[0]['id'])")
echo "Найден ID номенклатуры: ${BASIL_ID}"

echo ""
echo "3. Удаление номенклатуры 'Базилик свежий' "
curl -s -X DELETE "${BASE_URL}/api/entity/nomenclature/${BASIL_ID}" \
  -H "accept: application/json" | python3 -m json.tool --no-ensure-ascii

echo ""
echo "4. Повторное получение списка с рецептом после удаления "
curl -s -X POST "${BASE_URL}/api/filter/recipes" \
  -H "Content-Type: application/json" \
  -d "{}" | python3 -m json.tool --no-ensure-ascii

echo ""
echo "5. Просмотр журнала логов"
curl -s -X GET "${BASE_URL}/api/logs" \
  -H "accept: application/json" | python3 -m json.tool --no-ensure-ascii