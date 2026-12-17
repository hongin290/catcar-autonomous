# 🐱 CatCar 3D 쉘 모델링 (`mini_catbus_v10`)

아이폰 3D 스캔으로 실측한 RC카 하부 섀시(`휠베이스 258mm`, 아두이노 실장 높이 `+30mm`)에 맞춰 **미니쿠퍼 × 토토로 고양이 버스** 외관 쉘을 `v1 → v10`까지 반복 개선한 최종 3D 모델링 파일입니다.

- **최종 외형 치수 (`v10`)**: `380 × 205 × 147 mm` (휠베이스 `258 mm` 고정)
- **반영된 전자부품 컷아웃**: 전면 16×2 I2C LCD 그릴, LCD 상단 전방 초음파(`HC-SR04`), 후면 Ø6mm 브레이크 LED 2구, 후방 초음파(`HC-SR04`), 꼬리 서보(`SG90/SG180`) 마운트, 터치 모듈(`TTP223`) 여유 홀
- **조립 정렬 핀**: 분할 절단면(`x=15`, `x=-80`)에 **Ø2.1mm 핀 구멍 6개** 가공 → `1.75mm` 필라멘트를 `16mm`로 잘라 정렬 핀으로 삽입

## 파일 목록 (`stl/`)

| 파일명 | 대응 프린터 | 용도 및 출력 팁 |
| :--- | :--- | :--- |
| [mini_catbus_v10_frontSR04_assembled.stl](stl/mini_catbus_v10_frontSR04_assembled.stl) | 참고 / 뷰어용 | 최종 `v10` 전체 조립 쉘 (GitHub에서 바로 3D 회전 확인 가능) |
| [catbus_v10_frontSR04_assembly.glb](stl/catbus_v10_frontSR04_assembly.glb) | 3D 뷰어 / Blender | 하체 스캔 + 쉘 + LCD 결합 조립 모델 (`.glb`) |
| [Z18_catbus_v10_frontSR04_onepiece_tree.stl](stl/Z18_catbus_v10_frontSR04_onepiece_tree.stl) | MakerBot Replicator Z18 | 통짜 1회 출력용 (보강 트리 서포트 포함 — 슬라이서 Support OFF로 출력, 약 455g / 42.3시간) |
| [ReplicatorPlus_catbus_v10_frontSR04_front.stl](stl/ReplicatorPlus_catbus_v10_frontSR04_front.stl) | MakerBot Replicator+ | 앞 조각 (지붕 위 방향, 전방 초음파 홀 포함) |
| [ReplicatorPlus_catbus_v10_rear_A_middle_standing.stl](stl/ReplicatorPlus_catbus_v10_rear_A_middle_standing.stl) | MakerBot Replicator+ | 3분할 중간 조각 (`x = -80 ~ +15`) |
| [ReplicatorPlus_catbus_v10_rear_B_tail_standing.stl](stl/ReplicatorPlus_catbus_v10_rear_B_tail_standing.stl) | MakerBot Replicator+ | 3분할 뒤 조각 (`x < -80`, 후방 LED/초음파/꼬리 마운트) |
| [SketchSprint_catbus_v10_rear.stl](stl/SketchSprint_catbus_v10_rear.stl) | MakerBot Sketch Sprint | 2분할 뒤 조각 (220×220×220mm 정육면체 베드 대응) |
| [ears_x2_any_printer.stl](stl/ears_x2_any_printer.stl) | 모든 프린터 | 고양이 귀 1쌍 (별도 출력 후 상단 부착) |

## 검증 시각화 (`renders/`)

| 최종 v10 외형 & 치수 비교 (`v9 → v10`) | 16만 포인트 클라우드 하체·LCD·초음파 간섭 분석 |
| :---: | :---: |
| ![v10 프리뷰](renders/mini_catbus_v10_preview.png) | ![v10 간섭 검사](renders/mini_catbus_v10_clash_spec.png) |

![Z18 보강 트리 서포트 레이어 검증](renders/mini_catbus_v10_Z18_tree_reinforced_layers.png)
