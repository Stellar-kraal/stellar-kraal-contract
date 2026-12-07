import { Pool } from 'pg';
import { DatabaseConfig } from './database-config';
import { createPool } from 'pg';

const pool = createPool({
  user: DatabaseConfig.DB_USER,
  host: DatabaseConfig.DB_HOST,
  database: DatabaseConfig.DB_NAME,
  password: DatabaseConfig.DB_PASSWORD,
  port: DatabaseConfig.DB_PORT,
});

const database = {
  query: (sql: string, params: any[]) => {
    return new Promise((resolve, reject) => {
      pool.query(sql, params, (error, results) => {
        if (error) {
          reject(error);
        } else {
          resolve(results);
        }
      });
    });
  },
};

export { database };
