# Email draft (send it yourself after filling in the links)

**Subject:** CMP307 Project – 230408041 Selim Yazıcıoğlu – Database and Machine Learning Integration

Dear Professor,

Please find my CMP307 project deliverables below. The report (230408041_Selim_Yazicioglu.pdf) has also been uploaded to BirDeHa under "Project_Delivery_Report".

- **Project:** Predicting Customer Churn with PostgreSQL and Machine Learning
- **GitHub repository:** <https://github.com/windium/telco-churn-db-ml>
- **Medium article:** https://medium.com/@230408041/your-database-should-be-your-models-input-and-output-81584568c276
- **Demo video:** <DEMO_VIDEO_URL>
- **Architecture diagram:** attached (architecture.png / architecture.svg). The ER diagram is attached too (er_diagram.png).

Summary: the Telco Customer Churn dataset was imported into PostgreSQL 16 and normalized to 3NF. A Python model reads its features directly from a SQL view and compares Logistic Regression, Random Forest and kNN. Random Forest was best (F1 0.63, ROC-AUC 0.85). The predictions are written back to the database through stored procedures; triggers assign risk levels, and a procedure creates retention actions. A Flask dashboard displays the results from the database. Everything runs with Docker Compose.

Best regards,
Selim Yazıcıoğlu
230408041
