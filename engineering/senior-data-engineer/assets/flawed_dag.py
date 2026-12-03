from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.utils.dates import days_ago

dag = DAG("orders_etl", schedule_interval="@daily", start_date=days_ago(1))
load = BashOperator(task_id="load", bash_command="echo load", dag=dag)
