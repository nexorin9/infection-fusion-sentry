"""
数据模拟生成器 - 院感多源数据融合先行指标预警系统
生成30天×3数据源的模拟数据，供本地测试和演示使用
"""
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

from .models import EnvMonitoringRecord, InfectionCaseRecord, AUDRecord


class Simulator:
    """模拟数据生成器"""

    # 15个典型科室
    DEPARTMENTS = [
        "ICU", "心内科", "呼吸内科", "消化内科", "神经内科",
        "普外科", "骨科", "泌尿外科", "神经外科", "胸外科",
        "妇产科", "儿科", "感染科", "急诊科", "血液科"
    ]

    SAMPLE_TYPES = ["物体表面", "空气", "手", "医疗器械", "消毒液"]

    INFECTION_TYPES = [
        "上呼吸道", "下呼吸道", "泌尿系统", "血流",
        "手术切口", "胃肠道", "其他"
    ]

    REPORT_SOURCES = ["临床科室", "检验科", "院感科"]

    def __init__(self, seed: int = 42):
        """初始化模拟器，可设置随机种子保证可复现"""
        random.seed(seed)

    def generate_env_monitoring_data(self, days: int = 30) -> list:
        """
        生成环境监测模拟数据
        - 每天每个科室一次采样记录
        - 约5%阳性率（正常）
        - 注入3个异常点：ICU第10天阳性、呼吸内科第20天高菌落、急诊科第25天阳性
        """
        records = []
        start_date = date.today() - timedelta(days=days)

        # 预设异常点
        anomalies = {
            (10, "ICU"): {"result": "阳性", "colony": 520, "turnaround": 72},
            (20, "呼吸内科"): {"result": "阳性", "colony": 850, "turnaround": 96},
            (25, "急诊科"): {"result": "阳性", "colony": 380, "turnaround": 48},
        }

        for day_offset in range(days):
            record_date = start_date + timedelta(days=day_offset)
            for dept in self.DEPARTMENTS:
                # 检查是否为预设异常点
                is_anomaly = (day_offset, dept) in anomalies

                if is_anomaly:
                    anomaly = anomalies[(day_offset, dept)]
                    culture_result = anomaly["result"]
                    colony_count = anomaly["colony"]
                    turnaround_hours = anomaly["turnaround"]
                else:
                    # 95% 阴性，5% 阳性
                    if random.random() < 0.05:
                        culture_result = "阳性"
                        colony_count = random.randint(100, 300)
                        turnaround_hours = random.randint(24, 72)
                    else:
                        culture_result = "阴性"
                        colony_count = random.randint(5, 50)
                        turnaround_hours = random.randint(12, 48)

                records.append(EnvMonitoringRecord(
                    record_date=record_date,
                    dept_name=dept,
                    culture_result=culture_result,
                    turnaround_hours=turnaround_hours,
                    sample_type=random.choice(self.SAMPLE_TYPES),
                    colony_count=colony_count,
                    location=f"{dept}护士站"
                ))

        return records

    def generate_infection_case_data(self, days: int = 30) -> list:
        """
        生成感染病例模拟数据
        - 每天全院约5-15例新发感染
        - 某些科室有局部聚集信号
        - 注入：ICU第12-14天连续聚集（每天8-10例），心内科第22-23天聚集
        """
        records = []
        start_date = date.today() - timedelta(days=days)

        # 预设聚集
        clusters = {
            "ICU": [(12, 8), (13, 10), (14, 9)],  # day_offset -> count
            "心内科": [(22, 7), (23, 6)],
        }

        for day_offset in range(days):
            record_date = start_date + timedelta(days=day_offset)

            # 全院基础感染数
            base_cases = random.randint(5, 15)

            for dept in self.DEPARTMENTS:
                # 检查是否有聚集
                cluster_count = 0
                if dept in clusters:
                    for cluster_day, cluster_cases in clusters[dept]:
                        if cluster_day == day_offset:
                            cluster_count = cluster_cases
                            break

                if cluster_count > 0:
                    case_count = cluster_count
                else:
                    # 非聚集科室，按基础数随机
                    case_count = random.randint(0, 3)

                for _ in range(case_count):
                    records.append(InfectionCaseRecord(
                        record_date=record_date,
                        dept_name=dept,
                        infection_type=random.choice(self.INFECTION_TYPES),
                        report_source=random.choice(self.REPORT_SOURCES),
                        patient_id=f"P{random.randint(10000, 99999)}",
                        admission_date=record_date - timedelta(days=random.randint(1, 14)),
                        infection_site=random.choice(self.INFECTION_TYPES)
                    ))

        return records

    def generate_aud_data(self, days: int = 30) -> list:
        """
        生成AUD模拟数据
        - 每天每个科室一条AUD记录
        - 正常范围：30-80
        - 注入：ICU第11-15天AUD突增（120-150），呼吸内科第21-25天AUD升高（100-130）
        """
        records = []
        start_date = date.today() - timedelta(days=days)

        # 预设AUD突增
        aud_spikes = {
            "ICU": [(11, 135), (12, 142), (13, 138), (14, 145), (15, 128)],
            "呼吸内科": [(21, 118), (22, 125), (23, 122), (24, 130), (25, 115)],
        }

        for day_offset in range(days):
            record_date = start_date + timedelta(days=day_offset)

            for dept in self.DEPARTMENTS:
                # 检查是否有AUD突增
                is_spike = False
                spike_value = None
                if dept in aud_spikes:
                    for spike_day, spike_val in aud_spikes[dept]:
                        if spike_day == day_offset:
                            is_spike = True
                            spike_value = spike_val
                            break

                if is_spike:
                    aud_value = spike_value
                else:
                    # 正常AUD范围 30-80，带随机波动
                    aud_value = round(random.uniform(30, 80), 2)

                bed_count = random.choice([20, 30, 40, 50, 60])
                days_count = random.choice([30, 31])

                records.append(AUDRecord(
                    record_date=record_date,
                    dept_name=dept,
                    aud_value=aud_value,
                    bed_count=bed_count,
                    days=days_count,
                    ddd_total=round(aud_value * bed_count * days_count / 100, 2),
                    antibiotic_names=["头孢类", "青霉素类", "喹诺酮类"]
                ))

        return records

    def save_to_csv(self, records: list, output_path: Path):
        """将记录列表保存为CSV文件"""
        if not records:
            return

        # 根据记录类型确定字段
        record_type = type(records[0])

        if record_type == EnvMonitoringRecord:
            fieldnames = ["record_date", "dept_name", "culture_result",
                          "turnaround_hours", "sample_type", "colony_count", "location"]
        elif record_type == InfectionCaseRecord:
            fieldnames = ["record_date", "dept_name", "infection_type",
                          "report_source", "patient_id", "admission_date", "infection_site"]
        elif record_type == AUDRecord:
            fieldnames = ["record_date", "dept_name", "aud_value",
                          "bed_count", "days", "ddd_total", "antibiotic_names"]
        else:
            raise ValueError(f"Unknown record type: {record_type}")

        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for record in records:
                row = {}
                for field in fieldnames:
                    value = getattr(record, field, None)
                    if isinstance(value, (date, datetime)):
                        value = value.strftime("%Y-%m-%d")
                    elif isinstance(value, list):
                        value = "|".join(str(v) for v in value)
                    row[field] = value
                writer.writerow(row)


def main():
    """生成示例数据并保存到data/目录"""
    simulator = Simulator(seed=42)

    # 确保data目录存在
    data_dir = Path(__file__).parent.parent / "data"
    data_dir.mkdir(exist_ok=True)

    # 生成并保存环境监测数据
    env_records = simulator.generate_env_monitoring_data(days=30)
    simulator.save_to_csv(env_records, data_dir / "sample_env_monitoring.csv")
    print(f"生成环境监测数据: {len(env_records)} 条 -> {data_dir / 'sample_env_monitoring.csv'}")

    # 生成并保存感染病例数据
    infection_records = simulator.generate_infection_case_data(days=30)
    simulator.save_to_csv(infection_records, data_dir / "sample_infection_cases.csv")
    print(f"生成感染病例数据: {len(infection_records)} 条 -> {data_dir / 'sample_infection_cases.csv'}")

    # 生成并保存AUD数据
    aud_records = simulator.generate_aud_data(days=30)
    simulator.save_to_csv(aud_records, data_dir / "sample_aud.csv")
    print(f"生成AUD数据: {len(aud_records)} 条 -> {data_dir / 'sample_aud.csv'}")

    print("\n模拟数据生成完成！")


if __name__ == "__main__":
    main()