import pandas as pd
import streamlit as st

from vues.commun import depot, exiger

exiger("journal")
st.title("Journal des actions")
j = pd.DataFrame(depot().lister("journal"))
if j.empty:
    st.info("Journal vide.")
    st.stop()
j = j.sort_values("horodatage", ascending=False)
st.dataframe(j[["horodatage", "utilisateur", "action", "details"]], hide_index=True,
             width="stretch")
